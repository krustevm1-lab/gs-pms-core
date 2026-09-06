from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.auth import hash_password, verify_password
from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.schemas import (
    SetActionPasswordIn,
    SetSecondaryPasswordIn,
    UserAccountOut,
    UserAccountUpdateIn,
    VerifyActionPasswordIn,
)
from gs_pms.audit import record_audit_event
from gs_pms.domain.enums import AuditAction
from gs_pms.domain.models import User

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserAccountOut])
def list_users(session: Session = Depends(get_session)) -> list[User]:
    return list(session.execute(select(User).order_by(User.username)).scalars().all())


@router.post("/me/verify-action-password")
def verify_action_password(
    payload: VerifyActionPasswordIn,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Side-effect-free check used to gate the whole Users page on load - the
    page shows nothing (no table, no Deactivate/Reactivate) until this
    succeeds once, instead of prompting per click. The verified password is
    then reused client-side for the actual PATCH calls, which still verify
    it themselves - this endpoint doesn't grant anything on its own."""
    if current_user.action_password_hash is None or not verify_password(
        payload.password, current_user.action_password_hash
    ):
        raise HTTPException(status_code=400, detail="Incorrect confirmation password.")

    return {"verified": True}


@router.post("/me/action-password", response_model=UserAccountOut)
def set_action_password(
    payload: SetActionPasswordIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> User:
    """Sets or replaces the caller's own confirmation password - a personal
    second password (see User.action_password_hash's docstring), never
    something one admin sets for another. Direct replace, no current-password
    check - this is the one place it's changed, by the same admin who uses it
    at deactivation time."""
    current_user.action_password_hash = hash_password(payload.new_password)
    session.commit()

    return current_user


@router.post("/{user_id}/secondary-password", response_model=UserAccountOut)
def set_secondary_password(
    user_id: str,
    payload: SetSecondaryPasswordIn,
    session: Session = Depends(get_session),
) -> User:
    """Admin sets an alternate password on someone else's account (see
    User.secondary_password_hash's docstring) - lets the admin sign in as
    that account for a spot-check without it counting as the account's own
    use in Login Activity. The account holder is never shown this value."""
    user = session.get(User, user_id)

    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")

    user.secondary_password_hash = hash_password(payload.new_password)
    session.commit()

    return user


@router.patch("/{user_id}", response_model=UserAccountOut)
def update_user(
    user_id: str,
    payload: UserAccountUpdateIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> User:
    user = session.get(User, user_id)

    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")

    if user.id == current_user.id and not payload.active:
        # Otherwise the only admin account could lock itself out with no way
        # back in short of a direct database edit.
        raise HTTPException(status_code=400, detail="You can't deactivate your own account.")

    if user.active != payload.active:
        # Confirmation is against the *acting* user's own action password,
        # not the target account's - it's proving "this is really you at the
        # keyboard," not authorizing the target account in any way.
        if current_user.action_password_hash is None:
            raise HTTPException(
                status_code=400,
                detail="Set your confirmation password first before deactivating or reactivating an account.",
            )

        if not payload.action_password or not verify_password(
            payload.action_password, current_user.action_password_hash
        ):
            raise HTTPException(status_code=400, detail="Incorrect confirmation password.")

        before = user.active
        user.active = payload.active
        record_audit_event(
            session,
            action=AuditAction.USER_ACCESS_TOGGLED,
            entity_type="User",
            entity_id=user.id,
            summary=f"{'Activated' if payload.active else 'Deactivated'} {user.display_name}'s account.",
            before_state=f"active={before}",
            after_state=f"active={user.active}",
            actor=current_user.display_name,
        )

    session.commit()

    return user
