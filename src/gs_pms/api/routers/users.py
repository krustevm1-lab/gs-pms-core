from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.auth import hash_password, verify_password
from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.schemas import SetActionPasswordIn, UserAccountOut, UserAccountUpdateIn
from gs_pms.audit import record_audit_event
from gs_pms.domain.enums import AuditAction
from gs_pms.domain.models import User

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserAccountOut])
def list_users(session: Session = Depends(get_session)) -> list[User]:
    return list(session.execute(select(User).order_by(User.username)).scalars().all())


@router.post("/me/action-password", response_model=UserAccountOut)
def set_action_password(
    payload: SetActionPasswordIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> User:
    """Sets or replaces the caller's own confirmation password - a personal
    second password (see User.action_password_hash's docstring), never
    something one admin sets for another.

    Once one is already set, changing it requires the current one: without
    this, the confirmation password is worthless as a safeguard against an
    unattended/hijacked session - anyone at that session could just overwrite
    it with a password of their own choosing and defeat the whole point.
    First-time setup (no existing hash) needs no current password, since
    there's nothing yet to prove knowledge of.
    """
    if current_user.action_password_hash is not None:
        if not payload.current_password or not verify_password(
            payload.current_password, current_user.action_password_hash
        ):
            raise HTTPException(
                status_code=400,
                detail="Enter your current confirmation password to change it.",
            )

    current_user.action_password_hash = hash_password(payload.new_password)
    session.commit()

    return current_user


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
