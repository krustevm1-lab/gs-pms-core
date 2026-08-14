import datetime

from sqlalchemy import select

from gs_pms.domain.enums import ImportItemStatus, ReservationStatus
from gs_pms.domain.models import Apartment, Reservation, UnmatchedImportItem
from gs_pms.importers.kamm_import import (
    KammImportStatus,
    process_kamm_booking_email,
    resolve_unmatched_import_item,
)

EMAIL_WITH_EXPLICIT_UNIT = """
Reservation number: 5551112223
Guest name: Maria Ivanova
Check-in: 2026-10-01
Check-out: 2026-10-05
Room type: Apartment 76 - One Bedroom
"""

EMAIL_WITH_GENERIC_LABEL = """
Reservation number: 5551112224
Guest name: George Popov
Check-in: 2026-10-02
Check-out: 2026-10-06
Room type: Love Apartment
"""

EMAIL_MISSING_DATES = """
Reservation number: 5551112225
Guest name: No Dates Here
Room type: One Bedroom Apartment
"""


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_explicit_unit_in_email_creates_reservation_directly(seeded_session):
    outcome = process_kamm_booking_email(seeded_session, EMAIL_WITH_EXPLICIT_UNIT)

    assert outcome.status == KammImportStatus.IMPORTED
    assert outcome.reservation is not None
    assert outcome.reservation.apartment_id == _apartment(seeded_session, "76").id
    assert outcome.reservation.status == ReservationStatus.ACTIVE


def test_generic_room_label_is_queued_for_review_not_guessed(seeded_session):
    outcome = process_kamm_booking_email(seeded_session, EMAIL_WITH_GENERIC_LABEL)

    assert outcome.status == KammImportStatus.QUEUED_FOR_REVIEW
    assert outcome.reservation is None
    assert outcome.queue_item is not None
    assert outcome.queue_item.status == ImportItemStatus.PENDING
    assert outcome.queue_item.room_type_label == "Love Apartment"

    # No reservation should have been created anywhere.
    all_reservations = seeded_session.execute(select(Reservation)).scalars().all()
    assert len(all_reservations) == 0


def test_repeat_import_of_ambiguous_email_updates_not_duplicates_queue_item(seeded_session):
    process_kamm_booking_email(seeded_session, EMAIL_WITH_GENERIC_LABEL)
    process_kamm_booking_email(seeded_session, EMAIL_WITH_GENERIC_LABEL)

    items = seeded_session.execute(select(UnmatchedImportItem)).scalars().all()
    assert len(items) == 1


def test_incomplete_email_is_skipped_not_guessed(seeded_session):
    outcome = process_kamm_booking_email(seeded_session, EMAIL_MISSING_DATES)

    assert outcome.status == KammImportStatus.SKIPPED
    assert outcome.reservation is None
    assert outcome.queue_item is None

    assert seeded_session.execute(select(Reservation)).scalars().all() == []
    assert seeded_session.execute(select(UnmatchedImportItem)).scalars().all() == []


def test_operator_can_resolve_a_queued_item_to_the_correct_apartment(seeded_session):
    outcome = process_kamm_booking_email(seeded_session, EMAIL_WITH_GENERIC_LABEL)
    queue_item = outcome.queue_item

    apartment_92 = _apartment(seeded_session, "92")

    reservation = resolve_unmatched_import_item(seeded_session, queue_item, apartment_92.id)

    assert reservation.apartment_id == apartment_92.id
    assert reservation.check_in == datetime.date(2026, 10, 2)
    assert queue_item.status == ImportItemStatus.RESOLVED
    assert queue_item.resolved_apartment_id == apartment_92.id
    assert queue_item.resolved_reservation_id == reservation.id
