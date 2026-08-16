from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.routers.reservations import reservation_to_out
from gs_pms.api.schemas import DashboardSummaryOut
from gs_pms.dashboard import build_dashboard_summary

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryOut)
def get_dashboard_summary(session: Session = Depends(get_session)) -> DashboardSummaryOut:
    summary = build_dashboard_summary(session)

    return DashboardSummaryOut(
        today=summary.today,
        arrivals_today=[reservation_to_out(r) for r in summary.arrivals_today],
        departures_today=[reservation_to_out(r) for r in summary.departures_today],
        in_house=[reservation_to_out(r) for r in summary.in_house],
        upcoming_arrivals=[reservation_to_out(r) for r in summary.upcoming_arrivals],
        active_reservation_count=summary.active_reservation_count,
        pending_kamm_review_count=summary.pending_kamm_review_count,
        channel_mix=summary.channel_mix,
    )
