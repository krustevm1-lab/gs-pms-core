import datetime
import decimal

from sqlalchemy import select

from gs_pms.availability import upsert_reservation_from_external
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment, Guest
from gs_pms.importers.airbnb_email_import import (
    AirbnbImportStatus,
    process_airbnb_confirmation_email,
)
from gs_pms.importers.kamm_import import resolve_unmatched_import_item
from tests.test_airbnb_email_parser import REAL_BODY, REAL_SUBJECT

RECEIVED_AT = datetime.datetime(2026, 8, 10, 9, 0, tzinfo=datetime.timezone.utc)


def _get_apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_enriches_existing_reservation_on_exact_date_match(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    reservation, _ = upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-1",
        apartment_id=a5.id,
        check_in=datetime.date(2026, 8, 15),
        check_out=datetime.date(2026, 8, 19),
    )
    seeded_session.commit()

    outcome = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)

    assert outcome.status == AirbnbImportStatus.ENRICHED
    assert outcome.reservation.id == reservation.id
    # Identity is untouched - this stays a Booking reservation, not switched to Airbnb.
    assert outcome.reservation.channel == Channel.BOOKING
    assert outcome.reservation.external_reservation_id == "BOOKING-1"

    assert outcome.reservation.price == decimal.Decimal("612.00")
    assert outcome.reservation.commission == decimal.Decimal("94.86")
    assert outcome.reservation.currency == "EUR"
    assert "HM933AZM5C" in outcome.reservation.notes

    guest = seeded_session.get(Guest, outcome.reservation.guest_id)
    assert guest.full_name == "Mario Neaca"


def test_reprocessing_the_same_email_does_not_duplicate_the_note(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-1",
        apartment_id=a5.id,
        check_in=datetime.date(2026, 8, 15),
        check_out=datetime.date(2026, 8, 19),
    )
    seeded_session.commit()

    # The scheduler (every 15 min) and the login-triggered sync both re-run the
    # same fixed Gmail queries, so the same confirmation email gets handed to
    # this function repeatedly - enrichment must be idempotent, not just append.
    process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)
    outcome = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)
    outcome = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)

    assert outcome.reservation.notes.count("HM933AZM5C") == 1


def test_queues_for_review_when_no_reservation_matches_dates(seeded_session):
    outcome = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)

    assert outcome.status == AirbnbImportStatus.QUEUED_FOR_REVIEW
    assert outcome.queue_item is not None
    assert outcome.queue_item.channel == Channel.AIRBNB
    assert outcome.queue_item.external_reservation_id == "HM933AZM5C"
    assert outcome.queue_item.guest_name == "Mario Neaca"
    assert outcome.queue_item.price == decimal.Decimal("612.00")
    assert outcome.queue_item.check_in == datetime.date(2026, 8, 15)
    assert outcome.queue_item.check_out == datetime.date(2026, 8, 19)


def test_queues_for_review_when_multiple_reservations_match_dates(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")
    c22 = _get_apartment(seeded_session, "C22")

    upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-A",
        apartment_id=a5.id,
        check_in=datetime.date(2026, 8, 15),
        check_out=datetime.date(2026, 8, 19),
    )
    upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-B",
        apartment_id=c22.id,
        check_in=datetime.date(2026, 8, 15),
        check_out=datetime.date(2026, 8, 19),
    )
    seeded_session.commit()

    outcome = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)

    assert outcome.status == AirbnbImportStatus.QUEUED_FOR_REVIEW
    assert "2 active reservations" in outcome.reason


def test_skips_when_no_confirmation_code(seeded_session):
    outcome = process_airbnb_confirmation_email(
        seeded_session, "Some other email", "nothing useful here", RECEIVED_AT
    )

    assert outcome.status == AirbnbImportStatus.SKIPPED


def test_repeat_email_updates_the_same_pending_queue_item(seeded_session):
    first = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)
    second = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)

    assert first.queue_item.id == second.queue_item.id

    all_items = seeded_session.execute(
        select(type(first.queue_item)).where(type(first.queue_item).channel == Channel.AIRBNB)
    ).scalars().all()
    assert len(all_items) == 1


def test_resolving_airbnb_queue_item_carries_price_and_guest_into_reservation(seeded_session):
    outcome = process_airbnb_confirmation_email(seeded_session, REAL_SUBJECT, REAL_BODY, RECEIVED_AT)
    a5 = _get_apartment(seeded_session, "A5")

    reservation = resolve_unmatched_import_item(seeded_session, outcome.queue_item, a5.id)

    assert reservation.channel == Channel.AIRBNB
    assert reservation.check_in == datetime.date(2026, 8, 15)
    assert reservation.check_out == datetime.date(2026, 8, 19)
    assert reservation.price == decimal.Decimal("612.00")
    assert reservation.commission == decimal.Decimal("94.86")
    assert reservation.currency == "EUR"

    guest = seeded_session.get(Guest, reservation.guest_id)
    assert guest.full_name == "Mario Neaca"
