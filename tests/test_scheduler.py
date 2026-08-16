import datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms import scheduler
from gs_pms.db import make_session_factory
from gs_pms.domain.enums import Channel, SyncJobType, SyncRunStatus
from gs_pms.domain.models import Apartment, ChannelListing, SharedInventoryGroup, SyncRun
from gs_pms.gmail_client import KAMM_BOOKING_QUERY, GmailMessage, GmailNotAuthorizedError
from gs_pms.importers.ical import IcalFetchError


def _ics(uid: str, check_in: str, check_out: str) -> str:
    return (
        "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Test//EN\n"
        "BEGIN:VEVENT\n"
        f"UID:{uid}\n"
        f"DTSTART;VALUE=DATE:{check_in}\n"
        f"DTEND;VALUE=DATE:{check_out}\n"
        "SUMMARY:Reserved\n"
        "END:VEVENT\nEND:VCALENDAR\n"
    )


@pytest.fixture()
def sync_env(seeded_session: Session, monkeypatch):
    """run_all_syncs opens its own session via deps.new_session - point that
    at a fresh session on the same in-memory engine as the test's fixture,
    so both see the same data without sharing one Session instance across
    run_all_syncs' own commit/rollback/close lifecycle."""
    factory = make_session_factory(seeded_session.get_bind())
    monkeypatch.setattr(scheduler, "new_session", factory)
    # Gmail sync always runs too (no listings/groups configured for it to
    # skip) - stub it to a clean "nothing to do" unless a test overrides it.
    monkeypatch.setattr(scheduler, "get_gmail_service", lambda: object())
    monkeypatch.setattr(scheduler, "fetch_messages", lambda service, query, **kwargs: [])
    return seeded_session


def _runs(session: Session, job_type: SyncJobType) -> list[SyncRun]:
    session.expire_all()
    stmt = select(SyncRun).where(SyncRun.job_type == job_type)
    return list(session.execute(stmt).scalars().all())


def test_channel_listing_success_is_logged(sync_env: Session, monkeypatch):
    apartment = sync_env.execute(select(Apartment).where(Apartment.code == "C22")).scalar_one()
    listing = ChannelListing(
        apartment_id=apartment.id, channel=Channel.BOOKING, feed_url="https://example.invalid/a.ics"
    )
    sync_env.add(listing)
    sync_env.commit()

    monkeypatch.setattr(
        scheduler, "fetch_ical_feed", lambda url, **kwargs: _ics("evt-1", "20260910", "20260915")
    )

    scheduler.run_all_syncs()

    runs = _runs(sync_env, SyncJobType.CHANNEL_LISTING_ICAL)
    assert len(runs) == 1
    assert runs[0].status == SyncRunStatus.SUCCESS
    assert runs[0].target_label == "C22"
    assert "1 created" in runs[0].summary


def test_one_failing_listing_does_not_block_another(sync_env: Session, monkeypatch):
    c22 = sync_env.execute(select(Apartment).where(Apartment.code == "C22")).scalar_one()
    a61 = sync_env.execute(select(Apartment).where(Apartment.code == "A61")).scalar_one()
    sync_env.add_all(
        [
            ChannelListing(apartment_id=c22.id, channel=Channel.BOOKING, feed_url="https://bad.invalid/a.ics"),
            ChannelListing(apartment_id=a61.id, channel=Channel.BOOKING, feed_url="https://good.invalid/b.ics"),
        ]
    )
    sync_env.commit()

    def _fetch(url: str, **kwargs):
        if "bad" in url:
            raise IcalFetchError("feed host unreachable")
        return _ics("evt-2", "20260910", "20260915")

    monkeypatch.setattr(scheduler, "fetch_ical_feed", _fetch)

    scheduler.run_all_syncs()

    runs = {r.target_label: r for r in _runs(sync_env, SyncJobType.CHANNEL_LISTING_ICAL)}
    assert runs["C22"].status == SyncRunStatus.FAILED
    assert runs["C22"].error_message == "feed host unreachable"
    assert runs["A61"].status == SyncRunStatus.SUCCESS

    # A failure that leaves the session mid-rollback must not stop the
    # gmail syncs that run afterward in the same batch.
    assert len(_runs(sync_env, SyncJobType.KAMM_GMAIL)) == 1
    assert len(_runs(sync_env, SyncJobType.AIRBNB_GMAIL)) == 1


def test_inactive_and_urlless_listings_are_skipped(sync_env: Session, monkeypatch):
    apartment = sync_env.execute(select(Apartment).where(Apartment.code == "C22")).scalar_one()
    sync_env.add_all(
        [
            ChannelListing(apartment_id=apartment.id, channel=Channel.BOOKING, feed_url=None),
            ChannelListing(
                apartment_id=apartment.id,
                channel=Channel.AIRBNB,
                feed_url="https://example.invalid/x.ics",
                active=False,
            ),
        ]
    )
    sync_env.commit()

    def _fail(url: str, **kwargs):
        raise AssertionError("should never fetch an inactive or url-less listing")

    monkeypatch.setattr(scheduler, "fetch_ical_feed", _fail)

    scheduler.run_all_syncs()

    assert _runs(sync_env, SyncJobType.CHANNEL_LISTING_ICAL) == []


def test_shared_group_success_and_failure_isolated(sync_env: Session, monkeypatch):
    good = SharedInventoryGroup(code="AIRBNB-TEST-GOOD", channel=Channel.AIRBNB, feed_url="https://good.invalid/g.ics")
    bad = SharedInventoryGroup(code="AIRBNB-TEST-BAD", channel=Channel.AIRBNB, feed_url="https://bad.invalid/g.ics")
    sync_env.add_all([good, bad])
    sync_env.commit()

    def _fetch(url: str, **kwargs):
        if "bad" in url:
            raise IcalFetchError("timed out")
        return _ics("evt-3", "20260910", "20260915")

    monkeypatch.setattr(scheduler, "fetch_ical_feed", _fetch)

    scheduler.run_all_syncs()

    runs = {r.target_label: r for r in _runs(sync_env, SyncJobType.SHARED_GROUP_ICAL)}
    assert runs["AIRBNB-TEST-GOOD"].status == SyncRunStatus.SUCCESS
    assert runs["AIRBNB-TEST-BAD"].status == SyncRunStatus.FAILED
    assert runs["AIRBNB-TEST-BAD"].error_message == "timed out"


def test_kamm_gmail_not_authorized_records_failed_run_without_raising(sync_env: Session, monkeypatch):
    def _raise():
        raise GmailNotAuthorizedError("No token found.")

    monkeypatch.setattr(scheduler, "get_gmail_service", _raise)

    scheduler.run_all_syncs()  # must not raise

    kamm_runs = _runs(sync_env, SyncJobType.KAMM_GMAIL)
    airbnb_runs = _runs(sync_env, SyncJobType.AIRBNB_GMAIL)
    assert kamm_runs[0].status == SyncRunStatus.FAILED
    assert kamm_runs[0].error_message == "No token found."
    # Same unauthorized service object breaks both gmail jobs independently.
    assert airbnb_runs[0].status == SyncRunStatus.FAILED


def test_airbnb_gmail_success_records_counts(sync_env: Session, monkeypatch):
    monkeypatch.setattr(
        scheduler,
        "fetch_messages",
        lambda service, query, **kwargs: (
            []
            if query == KAMM_BOOKING_QUERY
            else [
                GmailMessage(
                    subject="irrelevant",
                    body="not a real confirmation email",
                    received_at=datetime.datetime(2026, 8, 10, 9, 0, tzinfo=datetime.timezone.utc),
                )
            ]
        ),
    )

    scheduler.run_all_syncs()

    airbnb_runs = _runs(sync_env, SyncJobType.AIRBNB_GMAIL)
    assert airbnb_runs[0].status == SyncRunStatus.SUCCESS
    assert "1 email(s) seen" in airbnb_runs[0].summary


def test_run_all_syncs_if_stale_runs_when_no_prior_runs_exist(sync_env: Session):
    scheduler.run_all_syncs_if_stale()

    assert len(_runs(sync_env, SyncJobType.KAMM_GMAIL)) == 1


def test_run_all_syncs_if_stale_skips_when_a_recent_run_exists(sync_env: Session):
    sync_env.add(
        SyncRun(
            job_type=SyncJobType.KAMM_GMAIL,
            target_label=None,
            status=SyncRunStatus.SUCCESS,
            summary="0 email(s) seen, 0 queued, 0 skipped",
            started_at=scheduler._utcnow() - datetime.timedelta(minutes=1),
            finished_at=scheduler._utcnow() - datetime.timedelta(minutes=1),
        )
    )
    sync_env.commit()

    scheduler.run_all_syncs_if_stale()

    # Only the seeded row from above - run_all_syncs_if_stale must not have run again.
    assert len(_runs(sync_env, SyncJobType.KAMM_GMAIL)) == 1


def test_run_all_syncs_if_stale_runs_again_once_the_gap_has_passed(sync_env: Session):
    sync_env.add(
        SyncRun(
            job_type=SyncJobType.KAMM_GMAIL,
            target_label=None,
            status=SyncRunStatus.SUCCESS,
            summary="0 email(s) seen, 0 queued, 0 skipped",
            started_at=scheduler._utcnow() - datetime.timedelta(minutes=10),
            finished_at=scheduler._utcnow() - datetime.timedelta(minutes=10),
        )
    )
    sync_env.commit()

    scheduler.run_all_syncs_if_stale(min_gap_minutes=5)

    assert len(_runs(sync_env, SyncJobType.KAMM_GMAIL)) == 2
