from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.schemas import UserAccountOut, UserAccountUpdateIn
from gs_pms.audit import record_audit_event
from gs_pms.domain.enums import AuditAction
from gs_pms.domain.models import User

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserAccountOut])
def list_users(session: Session = Depends(get_session)) -> list[User]:
    return list(session.execute(select(User).order_by(User.username)).scalars().all())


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
