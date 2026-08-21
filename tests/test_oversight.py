import datetime

from sqlalchemy import select

from gs_pms.audit import record_audit_event
from gs_pms.availability import create_reservation
from gs_pms.domain.enums import (
    AuditAction,
    CleaningStatus,
    CleaningTaskType,
    Channel,
    SyncJobType,
    SyncRunStatus,
)
from gs_pms.domain.models import Apartment, CleaningTask, SyncRun
from gs_pms.oversight import build_oversight_summary

NOW = datetime.datetime(2026, 8, 17, 12, 0, tzinfo=datetime.timezone.utc)


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_recent_activity_reflects_both_accounts(seeded_session):
    record_audit_event(
        seeded_session,
        action=AuditAction.RESERVATION_CREATED,
        entity_type="Reservation",
        entity_id="r1",
        summary="Manager did something.",
        actor="Manager",
    )
    record_audit_event(
        seeded_session,
        action=AuditAction.RESERVATION_CANCELLED,
        entity_type="Reservation",
        entity_id="r1",
        summary="Admin did something.",
        actor="Admin",
    )
    seeded_session.commit()

    summary = build_oversight_summary(seeded_session, now=NOW)

    assert [e.actor for e in summary.recent_activity] == ["Admin", "Manager"]


def test_sync_health_reports_latest_run_and_recent_failures_per_job_type(seeded_session):
    seeded_session.add(
        SyncRun(
            job_type=SyncJobType.AIRBNB_GMAIL,
            target_label="airbnb-confirmations",
            status=SyncRunStatus.FAILED,
            summary="Gmail unauthorized.",
            error_message="401",
            started_at=NOW - datetime.timedelta(hours=2),
            finished_at=NOW - datetime.timedelta(hours=2),
        )
    )
    seeded_session.add(
        SyncRun(
            job_type=SyncJobType.AIRBNB_GMAIL,
            target_label="airbnb-confirmations",
            status=SyncRunStatus.SUCCESS,
            summary="1 email processed.",
            started_at=NOW - datetime.timedelta(minutes=10),
            finished_at=NOW - datetime.timedelta(minutes=10),
        )
    )
    # Outside the 24h failure window - shouldn't count.
    seeded_session.add(
        SyncRun(
            job_type=SyncJobType.AIRBNB_GMAIL,
            target_label="airbnb-confirmations",
            status=SyncRunStatus.FAILED,
            summary="Old failure.",
            started_at=NOW - datetime.timedelta(hours=30),
            finished_at=NOW - datetime.timedelta(hours=30),
        )
    )
    seeded_session.commit()

    summary = build_oversight_summary(seeded_session, now=NOW)

    airbnb_health = next(h for h in summary.sync_health if h.job_type == SyncJobType.AIRBNB_GMAIL)
    assert airbnb_health.last_status == SyncRunStatus.SUCCESS
    assert airbnb_health.failures_last_24h == 1

    kamm_health = next(h for h in summary.sync_health if h.job_type == SyncJobType.KAMM_GMAIL)
    assert kamm_health.last_status is None
    assert kamm_health.failures_last_24h == 0


def test_pending_housekeeping_count_excludes_done_and_out_of_window(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    c22 = _apartment(seeded_session, "C22")
    c26 = _apartment(seeded_session, "C26")

    today = NOW.date()

    pending = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=today - datetime.timedelta(days=5), check_out=today,
    )
    done = create_reservation(
        seeded_session, apartment_id=c22.id, channel=Channel.DIRECT,
        check_in=today - datetime.timedelta(days=5), check_out=today - datetime.timedelta(days=1),
    )
    seeded_session.add(
        CleaningTask(
            reservation_id=done.id,
            task_type=CleaningTaskType.DEPARTURE,
            task_date=done.check_out,
            status=CleaningStatus.DONE,
        )
    )
    create_reservation(  # checkout far outside the lookahead window
        seeded_session, apartment_id=c26.id, channel=Channel.DIRECT,
        check_in=today + datetime.timedelta(days=40), check_out=today + datetime.timedelta(days=42),
    )
    seeded_session.commit()

    summary = build_oversight_summary(seeded_session, now=NOW)

    assert summary.pending_housekeeping_count == 1


def test_unpaid_reservation_count(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    c22 = _apartment(seeded_session, "C22")

    unpaid = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=NOW.date(), check_out=NOW.date() + datetime.timedelta(days=2),
    )
    paid = create_reservation(
        seeded_session, apartment_id=c22.id, channel=Channel.DIRECT,
        check_in=NOW.date(), check_out=NOW.date() + datetime.timedelta(days=2),
    )
    paid.paid = True
    seeded_session.commit()

    summary = build_oversight_summary(seeded_session, now=NOW)

    assert summary.unpaid_reservation_count == 1
    assert summary.active_reservation_count == 2
