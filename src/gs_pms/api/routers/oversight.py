from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import AuditLogEntryOut, OversightSummaryOut, SyncHealthOut
from gs_pms.oversight import build_oversight_summary

router = APIRouter(prefix="/oversight", tags=["oversight"])


@router.get("/summary", response_model=OversightSummaryOut)
def get_oversight_summary(session: Session = Depends(get_session)) -> OversightSummaryOut:
    summary = build_oversight_summary(session)

    return OversightSummaryOut(
        recent_activity=[AuditLogEntryOut.model_validate(e) for e in summary.recent_activity],
        sync_health=[
            SyncHealthOut(
                job_type=h.job_type,
                last_status=h.last_status,
                last_finished_at=h.last_finished_at,
                last_summary=h.last_summary,
                failures_last_24h=h.failures_last_24h,
            )
            for h in summary.sync_health
        ],
        pending_kamm_review_count=summary.pending_kamm_review_count,
        pending_shared_queue_count=summary.pending_shared_queue_count,
        pending_housekeeping_count=summary.pending_housekeeping_count,
        unpaid_reservation_count=summary.unpaid_reservation_count,
        active_reservation_count=summary.active_reservation_count,
        total_apartments=summary.total_apartments,
        total_guests=summary.total_guests,
    )
