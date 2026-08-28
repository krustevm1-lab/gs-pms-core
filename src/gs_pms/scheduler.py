"""Background scheduler for the syncs that otherwise only run when someone
clicks "sync now" on KAMM Review or Feeds.

Every individual sync attempt (one channel listing, one shared group, or one
Gmail query) reuses the exact same functions the manual buttons call - the
scheduler is a different trigger for the same vetted code path, not a
parallel implementation with its own logic. Each attempt is isolated: one
apartment's broken feed URL or a transient Gmail hiccup logs a failed
SyncRun and moves on, it never aborts the rest of the batch or raises out of
run_all_syncs (an unhandled exception here would kill the scheduler thread
silently, which is exactly the "automations must not break silently" risk
this exists to avoid).
"""

from __future__ import annotations

import datetime
import logging
import sys

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import new_session
from gs_pms.beds24_health import Beds24ApiError, Beds24AuthError, check_beds24_property_health
from gs_pms.domain.enums import SyncJobType, SyncRunStatus
from gs_pms.domain.models import Beds24RoomMapping, ChannelListing, SharedInventoryGroup, SyncRun
from gs_pms.gmail_client import (
    KAMM_BOOKING_QUERY,
    GmailNotAuthorizedError,
    airbnb_confirmation_query,
    fetch_messages,
    get_gmail_service,
)
from gs_pms.importers.airbnb_email_import import AirbnbImportStatus, process_airbnb_confirmation_email
from gs_pms.importers.ical import IcalFetchError, fetch_ical_feed, sync_ical_feed
from gs_pms.importers.kamm_import import KammImportStatus, process_kamm_booking_notification
from gs_pms.importers.shared_ical import sync_shared_ical_feed

logger = logging.getLogger("gs_pms.scheduler")

SYNC_INTERVAL_MINUTES = 15
# Bookings don't change on a fixed cadence the way a feed needs re-polling,
# so this doesn't need the 15-minute rhythm - it's a safety net for a
# property whose webhook was never wired up (or stopped), not a primary
# sync path. Once a day is enough to catch a gap before it goes stale for
# too long, without hammering Beds24's API for every property constantly.
BEDS24_HEALTH_CHECK_INTERVAL_HOURS = 24

_scheduler: BackgroundScheduler | None = None


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _record(
    session: Session,
    *,
    job_type: SyncJobType,
    target_label: str | None,
    started_at: datetime.datetime,
    status: SyncRunStatus,
    summary: str,
    error_message: str | None = None,
) -> None:
    session.add(
        SyncRun(
            job_type=job_type,
            target_label=target_label,
            status=status,
            summary=summary,
            error_message=error_message,
            started_at=started_at,
            finished_at=_utcnow(),
        )
    )
    session.commit()


def _sync_channel_listings(session: Session) -> None:
    stmt = (
        select(ChannelListing)
        .options(selectinload(ChannelListing.apartment))
        .where(ChannelListing.active.is_(True), ChannelListing.feed_url.is_not(None))
    )
    listings = session.execute(stmt).scalars().all()

    for listing in listings:
        started_at = _utcnow()
        label = listing.apartment.code
        try:
            ics_text = fetch_ical_feed(listing.feed_url)
            result = sync_ical_feed(session, listing, ics_text)
            summary = (
                f"{result.events_seen} events - {result.created} created, "
                f"{result.updated} updated, {result.cancelled} cancelled"
            )
            _record(
                session,
                job_type=SyncJobType.CHANNEL_LISTING_ICAL,
                target_label=label,
                started_at=started_at,
                status=SyncRunStatus.SUCCESS,
                summary=summary,
            )
        except IcalFetchError as exc:
            session.rollback()
            _record(
                session,
                job_type=SyncJobType.CHANNEL_LISTING_ICAL,
                target_label=label,
                started_at=started_at,
                status=SyncRunStatus.FAILED,
                summary="Feed fetch failed.",
                error_message=str(exc),
            )
        except Exception as exc:  # noqa: BLE001 - a broken listing must not stop the rest
            session.rollback()
            logger.exception("Channel listing sync failed for %s", label)
            _record(
                session,
                job_type=SyncJobType.CHANNEL_LISTING_ICAL,
                target_label=label,
                started_at=started_at,
                status=SyncRunStatus.FAILED,
                summary="Unexpected error.",
                error_message=str(exc),
            )


def _sync_shared_groups(session: Session) -> None:
    stmt = select(SharedInventoryGroup).where(
        SharedInventoryGroup.active.is_(True), SharedInventoryGroup.feed_url.is_not(None)
    )
    groups = session.execute(stmt).scalars().all()

    for group in groups:
        started_at = _utcnow()
        try:
            ics_text = fetch_ical_feed(group.feed_url)
            result = sync_shared_ical_feed(session, group, ics_text)
            summary = (
                f"{result.events_seen} events - {result.created} created, "
                f"{result.updated} updated, {result.cancelled} cancelled"
            )
            _record(
                session,
                job_type=SyncJobType.SHARED_GROUP_ICAL,
                target_label=group.code,
                started_at=started_at,
                status=SyncRunStatus.SUCCESS,
                summary=summary,
            )
        except IcalFetchError as exc:
            session.rollback()
            _record(
                session,
                job_type=SyncJobType.SHARED_GROUP_ICAL,
                target_label=group.code,
                started_at=started_at,
                status=SyncRunStatus.FAILED,
                summary="Feed fetch failed.",
                error_message=str(exc),
            )
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            logger.exception("Shared group sync failed for %s", group.code)
            _record(
                session,
                job_type=SyncJobType.SHARED_GROUP_ICAL,
                target_label=group.code,
                started_at=started_at,
                status=SyncRunStatus.FAILED,
                summary="Unexpected error.",
                error_message=str(exc),
            )


def _sync_kamm_gmail(session: Session) -> None:
    started_at = _utcnow()
    try:
        service = get_gmail_service()
        messages = fetch_messages(service, KAMM_BOOKING_QUERY)

        queued = 0
        skipped = 0
        for message in messages:
            outcome = process_kamm_booking_notification(session, message.body)
            if outcome.status == KammImportStatus.QUEUED_FOR_REVIEW:
                queued += 1
            else:
                skipped += 1
        session.commit()

        _record(
            session,
            job_type=SyncJobType.KAMM_GMAIL,
            target_label=None,
            started_at=started_at,
            status=SyncRunStatus.SUCCESS,
            summary=f"{len(messages)} email(s) seen, {queued} queued, {skipped} skipped",
        )
    except GmailNotAuthorizedError as exc:
        session.rollback()
        _record(
            session,
            job_type=SyncJobType.KAMM_GMAIL,
            target_label=None,
            started_at=started_at,
            status=SyncRunStatus.FAILED,
            summary="Gmail not authorized.",
            error_message=str(exc),
        )
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        logger.exception("KAMM Gmail sync failed")
        _record(
            session,
            job_type=SyncJobType.KAMM_GMAIL,
            target_label=None,
            started_at=started_at,
            status=SyncRunStatus.FAILED,
            summary="Unexpected error.",
            error_message=str(exc),
        )


def _sync_airbnb_gmail(session: Session) -> None:
    started_at = _utcnow()
    try:
        service = get_gmail_service()
        messages = fetch_messages(service, airbnb_confirmation_query())

        enriched = 0
        queued = 0
        skipped = 0
        for message in messages:
            outcome = process_airbnb_confirmation_email(
                session, message.subject, message.body, message.received_at
            )
            if outcome.status == AirbnbImportStatus.ENRICHED:
                enriched += 1
            elif outcome.status == AirbnbImportStatus.QUEUED_FOR_REVIEW:
                queued += 1
            else:
                skipped += 1
        session.commit()

        _record(
            session,
            job_type=SyncJobType.AIRBNB_GMAIL,
            target_label=None,
            started_at=started_at,
            status=SyncRunStatus.SUCCESS,
            summary=f"{len(messages)} email(s) seen, {enriched} enriched, {queued} queued, {skipped} skipped",
        )
    except GmailNotAuthorizedError as exc:
        session.rollback()
        _record(
            session,
            job_type=SyncJobType.AIRBNB_GMAIL,
            target_label=None,
            started_at=started_at,
            status=SyncRunStatus.FAILED,
            summary="Gmail not authorized.",
            error_message=str(exc),
        )
    except Exception as exc:  # noqa: BLE001
        session.rollback()
        logger.exception("Airbnb Gmail sync failed")
        _record(
            session,
            job_type=SyncJobType.AIRBNB_GMAIL,
            target_label=None,
            started_at=started_at,
            status=SyncRunStatus.FAILED,
            summary="Unexpected error.",
            error_message=str(exc),
        )


def run_beds24_health_check() -> None:
    """One SyncRun per connected Beds24 property (mirrors _sync_channel_listings'
    one-row-per-listing pattern), FAILED when bookings are missing so a gap
    shows up on Sync Runs/Oversight the same way a broken feed already does,
    instead of only being found by chance like 7065 was."""
    session = new_session()
    try:
        stmt = select(Beds24RoomMapping).where(Beds24RoomMapping.active.is_(True))
        mappings = session.execute(stmt).scalars().all()

        for mapping in mappings:
            started_at = _utcnow()
            label = str(mapping.beds24_property_id)
            try:
                result = check_beds24_property_health(session, mapping)
                if result.missing:
                    _record(
                        session,
                        job_type=SyncJobType.BEDS24_HEALTH_CHECK,
                        target_label=label,
                        started_at=started_at,
                        status=SyncRunStatus.FAILED,
                        summary=(
                            f"{len(result.missing)} of {result.bookings_checked} Beds24 bookings are "
                            "missing from our system - run a backfill for this property."
                        ),
                        error_message="\n".join(result.missing),
                    )
                else:
                    _record(
                        session,
                        job_type=SyncJobType.BEDS24_HEALTH_CHECK,
                        target_label=label,
                        started_at=started_at,
                        status=SyncRunStatus.SUCCESS,
                        summary=f"{result.bookings_checked} Beds24 booking(s) checked, all present.",
                    )
            except (Beds24AuthError, Beds24ApiError) as exc:
                session.rollback()
                _record(
                    session,
                    job_type=SyncJobType.BEDS24_HEALTH_CHECK,
                    target_label=label,
                    started_at=started_at,
                    status=SyncRunStatus.FAILED,
                    summary="Could not reach Beds24.",
                    error_message=str(exc),
                )
            except Exception as exc:  # noqa: BLE001 - one bad property must not stop the rest
                session.rollback()
                logger.exception("Beds24 health check failed for property %s", label)
                _record(
                    session,
                    job_type=SyncJobType.BEDS24_HEALTH_CHECK,
                    target_label=label,
                    started_at=started_at,
                    status=SyncRunStatus.FAILED,
                    summary="Unexpected error.",
                    error_message=str(exc),
                )
    finally:
        session.close()


def run_all_syncs() -> None:
    """Entry point for both the scheduled tick and tests. Each of the four
    sub-syncs opens/uses the same session but is independently try/excepted
    inside its own function, so nothing here can let one bad feed take the
    others down with it."""
    session = new_session()
    try:
        _sync_channel_listings(session)
        _sync_shared_groups(session)
        _sync_kamm_gmail(session)
        _sync_airbnb_gmail(session)
    finally:
        session.close()


LOGIN_TRIGGER_MIN_GAP_MINUTES = 5


def _as_utc(dt: datetime.datetime) -> datetime.datetime:
    return dt.replace(tzinfo=datetime.timezone.utc) if dt.tzinfo is None else dt.astimezone(datetime.timezone.utc)


def run_all_syncs_if_stale(min_gap_minutes: int = LOGIN_TRIGGER_MIN_GAP_MINUTES) -> None:
    """Login-triggered fallback for a "sleeps when idle" free host, before
    an always-on host is picked: a sleeping service's interval scheduler
    doesn't tick while asleep, so a sync would otherwise only happen when
    someone manually clicks "sync now." This gives every login a chance to
    catch up instead - called from the login endpoint as a background task,
    so it never slows down the login response itself.

    Skips if a sync already ran recently (the interval scheduler is alive
    on an always-on host, or two people logged in close together) so
    back-to-back logins don't hammer Gmail/iCal feeds needlessly. Safe to
    leave wired in permanently even after moving to an always-on host -
    it's a no-op there since the interval scheduler keeps things fresh.
    """
    session = new_session()
    try:
        latest = session.execute(
            select(SyncRun.started_at).order_by(SyncRun.started_at.desc()).limit(1)
        ).scalar_one_or_none()
    finally:
        session.close()

    if latest is not None and _utcnow() - _as_utc(latest) < datetime.timedelta(minutes=min_gap_minutes):
        return

    run_all_syncs()


def start_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        return

    # A test constructing TestClient(app) runs this exact lifespan. Without
    # this guard, every such test would start a real background thread that
    # calls the real (working, on this machine) Gmail credential - an
    # unintended live API call as a side effect of running the test suite,
    # not a deliberate app action. Structural guard, not just "don't fire
    # immediately": a job scheduled minutes out would still be a live,
    # armed thread for the rest of the test process's life otherwise.
    if "pytest" in sys.modules:
        return

    _scheduler = BackgroundScheduler()
    _scheduler.add_job(
        run_all_syncs,
        "interval",
        minutes=SYNC_INTERVAL_MINUTES,
        id="run_all_syncs",
        # No next_run_time=now here (no eager first run) - the
        # login-triggered run_all_syncs_if_stale fallback already covers
        # "give fresh data right after a restart," so the interval
        # scheduler doesn't also need to fire immediately on startup.
    )
    _scheduler.add_job(
        run_beds24_health_check,
        "interval",
        hours=BEDS24_HEALTH_CHECK_INTERVAL_HOURS,
        id="beds24_health_check",
        next_run_time=_utcnow(),
        # Unlike run_all_syncs, this one does run immediately on startup -
        # a 24h interval means a restart shortly after the last tick would
        # otherwise leave a gap invisible for nearly a full day.
    )
    _scheduler.start()


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
