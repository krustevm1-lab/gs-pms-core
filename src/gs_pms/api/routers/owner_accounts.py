"""Admin-only management of owner portal logins - creating/resetting an
owner's username+password (there's no self-registration, no email system
to send an invite through - see owner_auth.py's module docstring), and the
same active kill-switch pattern already used for staff Users.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.auth import hash_password
from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.schemas import OwnerAccountOut, OwnerAccountUpdateIn, SetOwnerCredentialsIn
from gs_pms.audit import record_audit_event
from gs_pms.domain.enums import AuditAction
from gs_pms.domain.models import Owner, User

router = APIRouter(prefix="/owner-accounts", tags=["owner-accounts"])


def _to_out(owner: Owner) -> OwnerAccountOut:
    return OwnerAccountOut(
        id=owner.id,
        name=owner.name,
        username=owner.username,
        has_account=owner.username is not None,
        active=owner.active,
    )


@router.get("", response_model=list[OwnerAccountOut])
def list_owner_accounts(session: Session = Depends(get_session)) -> list[OwnerAccountOut]:
    owners = session.execute(select(Owner).order_by(Owner.name)).scalars().all()
    return [_to_out(owner) for owner in owners]


@router.post("/{owner_id}/set-credentials", response_model=OwnerAccountOut)
def set_owner_credentials(
    owner_id: str,
    payload: SetOwnerCredentialsIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> OwnerAccountOut:
    owner = session.get(Owner, owner_id)

    if owner is None:
        raise HTTPException(status_code=404, detail="Owner not found.")

    existing = session.execute(
        select(Owner).where(Owner.username == payload.username, Owner.id != owner_id)
    ).scalar_one_or_none()

    if existing is not None:
        raise HTTPException(status_code=409, detail="That username is already taken by another owner.")

    had_account_before = owner.username is not None
    owner.username = payload.username
    owner.password_hash = hash_password(payload.password)

    record_audit_event(
        session,
        action=AuditAction.USER_ACCESS_TOGGLED,
        entity_type="Owner",
        entity_id=owner.id,
        summary=(
            f"{'Reset' if had_account_before else 'Created'} portal login for owner {owner.name}."
        ),
        actor=current_user.display_name,
    )
    session.commit()

    return _to_out(owner)


@router.patch("/{owner_id}", response_model=OwnerAccountOut)
def update_owner_account(
    owner_id: str,
    payload: OwnerAccountUpdateIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> OwnerAccountOut:
    owner = session.get(Owner, owner_id)

    if owner is None:
        raise HTTPException(status_code=404, detail="Owner not found.")

    if owner.active != payload.active:
        before = owner.active
        owner.active = payload.active
        record_audit_event(
            session,
            action=AuditAction.USER_ACCESS_TOGGLED,
            entity_type="Owner",
            entity_id=owner.id,
            summary=f"{'Activated' if payload.active else 'Deactivated'} {owner.name}'s portal login.",
            before_state=f"active={before}",
            after_state=f"active={owner.active}",
            actor=current_user.display_name,
        )

    session.commit()

    return _to_out(owner)
