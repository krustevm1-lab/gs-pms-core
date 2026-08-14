from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import AuditLogEntryOut
from gs_pms.audit import list_recent_audit_entries
from gs_pms.domain.models import AuditLogEntry

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=list[AuditLogEntryOut])
def list_audit_entries(session: Session = Depends(get_session)) -> list[AuditLogEntry]:
    return list_recent_audit_entries(session)
