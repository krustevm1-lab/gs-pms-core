from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import LoginEventOut
from gs_pms.domain.models import LoginEvent

router = APIRouter(prefix="/login-events", tags=["login-events"])


@router.get("", response_model=list[LoginEventOut])
def list_login_events(session: Session = Depends(get_session)) -> list[LoginEventOut]:
    stmt = (
        select(LoginEvent)
        .options(selectinload(LoginEvent.user))
        .order_by(LoginEvent.created_at.desc())
        .limit(500)
    )
    events = session.execute(stmt).scalars().all()

    return [
        LoginEventOut(
            id=event.id,
            username=event.user.username,
            display_name=event.user.display_name,
            role=event.user.role,
            created_at=event.created_at,
        )
        for event in events
    ]
