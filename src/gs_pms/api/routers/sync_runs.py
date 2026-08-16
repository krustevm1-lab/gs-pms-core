from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import SyncRunOut
from gs_pms.domain.models import SyncRun

router = APIRouter(prefix="/sync-runs", tags=["sync-runs"])


@router.get("", response_model=list[SyncRunOut])
def list_sync_runs(session: Session = Depends(get_session)) -> list[SyncRun]:
    stmt = select(SyncRun).order_by(SyncRun.started_at.desc()).limit(100)
    return session.execute(stmt).scalars().all()
