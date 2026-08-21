"""Admin-only oversight: one screen answering "what's happening right now"
across the whole system - recent manual activity (both accounts), automation
health per sync job type, and every operator queue's pending count - instead
of clicking through Audit Log, Sync Runs, KAMM Review, Shared Queue, and
Housekeeping separately to piece it together. Read-only: this is a view over
existing data, not its own workflow.
"""

from __future__ import annotations

import dataclasses
import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gs_pms.audit import list_recent_audit_entries
from gs_pms.domain.enums import (
    CleaningStatus,
    CleaningTaskType,
    ImportItemStatus,
    ReservationStatus,
    SyncJobType,
    SyncRunStatus,
)
from gs_pms.domain.models import (
    Apartment,
    AuditLogEntry,
    CleaningTask,
    Guest,
    Reservation,
    SharedQueueItem,
    SyncRun,
    UnmatchedImportItem,
)

RECENT_ACTIVITY_LIMIT = 10
FAILURE_LOOKBACK_HOURS = 24

# Mirrors housekeeping.py's own default window - oversight's pending count
# should match what the Housekeeping page itself considers "in scope",
# not every checkout that ever existed.
HOUSEKEEPING_LOOKBACK_DAYS = 3
HOUSEKEEPING_LOOKAHEAD_DAYS = 14


@dataclasses.dataclass
class SyncHealth:
    job_type: SyncJobType
    last_status: SyncRunStatus | None
    last_finished_at: datetime.datetime | None
    last_summary: str | None
    failures_last_24h: int


@dataclasses.dataclass
class OversightSummary:
    recent_activity: list[AuditLogEntry]
    sync_health: list[SyncHealth]
    pending_kamm_review_count: int
    pending_shared_queue_count: int
    pending_housekeeping_count: int
    unpaid_reservation_count: int
    active_reservation_count: int
    total_apartments: int
    total_guests: int


def build_oversight_summary(
    session: Session, *, now: datetime.datetime | None = None
) -> OversightSummary:
    now = now or datetime.datetime.now(datetime.timezone.utc)
    since = now - datetime.timedelta(hours=FAILURE_LOOKBACK_HOURS)

    recent_activity = list_recent_audit_entries(session, limit=RECENT_ACTIVITY_LIMIT)

    sync_health = []
    for job_type in SyncJobType:
        last_run = session.execute(
            select(SyncRun)
            .where(SyncRun.job_type == job_type)
            .order_by(SyncRun.started_at.desc())
            .limit(1)
        ).scalar_one_or_none()

        failures_last_24h = session.execute(
            select(func.count())
            .select_from(SyncRun)
            .where(
                SyncRun.job_type == job_type,
                SyncRun.status == SyncRunStatus.FAILED,
                SyncRun.started_at >= since,
            )
        ).scalar_one()

        sync_health.append(
            SyncHealth(
                job_type=job_type,
                last_status=last_run.status if last_run else None,
                last_finished_at=last_run.finished_at if last_run else None,
                last_summary=last_run.summary if last_run else None,
                failures_last_24h=failures_last_24h,
            )
        )

    pending_kamm_review_count = session.execute(
        select(func.count())
        .select_from(UnmatchedImportItem)
        .where(UnmatchedImportItem.status == ImportItemStatus.PENDING)
    ).scalar_one()

    pending_shared_queue_count = session.execute(
        select(func.count())
        .select_from(SharedQueueItem)
        .where(SharedQueueItem.resolved_reservation_id.is_(None))
    ).scalar_one()

    active_reservations = session.execute(
        select(Reservation).where(Reservation.status == ReservationStatus.ACTIVE)
    ).scalars().all()

    # Specifically the checkout/departure task - an arrival-prep or
    # mid-stay clean being done doesn't mean the post-checkout turnover is.
    done_reservation_ids = {
        task.reservation_id
        for task in session.execute(
            select(CleaningTask).where(
                CleaningTask.status == CleaningStatus.DONE,
                CleaningTask.task_type == CleaningTaskType.DEPARTURE,
            )
        ).scalars()
    }
    today = now.date()
    window_start = today - datetime.timedelta(days=HOUSEKEEPING_LOOKBACK_DAYS)
    window_end = today + datetime.timedelta(days=HOUSEKEEPING_LOOKAHEAD_DAYS)
    pending_housekeeping_count = sum(
        1
        for r in active_reservations
        if window_start <= r.check_out <= window_end and r.id not in done_reservation_ids
    )

    unpaid_reservation_count = sum(1 for r in active_reservations if not r.paid)

    total_apartments = session.execute(select(func.count()).select_from(Apartment)).scalar_one()
    total_guests = session.execute(select(func.count()).select_from(Guest)).scalar_one()

    return OversightSummary(
        recent_activity=recent_activity,
        sync_health=sync_health,
        pending_kamm_review_count=pending_kamm_review_count,
        pending_shared_queue_count=pending_shared_queue_count,
        pending_housekeeping_count=pending_housekeeping_count,
        unpaid_reservation_count=unpaid_reservation_count,
        active_reservation_count=len(active_reservations),
        total_apartments=total_apartments,
        total_guests=total_guests,
    )
