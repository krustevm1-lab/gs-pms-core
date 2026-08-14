import datetime

from sqlalchemy import select

from gs_pms.domain.enums import ImportItemStatus
from gs_pms.domain.models import Apartment, Reservation, UnmatchedImportItem
from gs_pms.importers.kamm_import import (
    KammImportStatus,
    process_kamm_booking_notification,
    resolve_unmatched_import_item,
)

REAL_KAMM_EMAIL = """
Booking.com - Нова резервация! (6381039207, петък, 14 август 2026 г.)

Booking confirmation — 6381039207
Вие току-що получихте резервация от Booking.com гост.

https://admin.booking.com/hotel/hoteladmin/extranet_ng/manage/booking.html?res_id=6381039207&hotel_id=13885890&lang=bg&from_confirmation_email=1
"""

NON_KAMM_EMAIL = REAL_KAMM_EMAIL.replace("hotel_id=13885890", "hotel_id=99999999").replace(
    "6381039207", "1112223334"
)


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_notification_is_queued_never_auto_booked(seeded_session):
    outcome = process_kamm_booking_notification(seeded_session, REAL_KAMM_EMAIL)

    assert outcome.status == KammImportStatus.QUEUED_FOR_REVIEW
    assert outcome.queue_item is not None
    assert outcome.queue_item.external_reservation_id == "6381039207"
    assert outcome.queue_item.status == ImportItemStatus.PENDING
    assert outcome.queue_item.check_out is None  # genuinely unknown from this source

    # No reservation exists yet - only the operator, after checking the
    # extranet, can supply the real dates and apartment.
    assert seeded_session.execute(select(Reservation)).scalars().all() == []


def test_repeat_notification_updates_not_duplicates_the_queue_item(seeded_session):
    process_kamm_booking_notification(seeded_session, REAL_KAMM_EMAIL)
    process_kamm_booking_notification(seeded_session, REAL_KAMM_EMAIL)

    items = seeded_session.execute(select(UnmatchedImportItem)).scalars().all()
    assert len(items) == 1


def test_non_kamm_hotel_id_is_skipped(seeded_session):
    outcome = process_kamm_booking_notification(seeded_session, NON_KAMM_EMAIL)

    assert outcome.status == KammImportStatus.SKIPPED
    assert outcome.queue_item is None
    assert seeded_session.execute(select(UnmatchedImportItem)).scalars().all() == []


def test_email_without_reservation_number_is_skipped(seeded_session):
    outcome = process_kamm_booking_notification(seeded_session, "No booking info here at all.")

    assert outcome.status == KammImportStatus.SKIPPED
    assert outcome.queue_item is None


def test_operator_resolves_with_real_details_from_the_extranet(seeded_session):
    outcome = process_kamm_booking_notification(seeded_session, REAL_KAMM_EMAIL)
    queue_item = outcome.queue_item

    apartment_92 = _apartment(seeded_session, "92")

    reservation = resolve_unmatched_import_item(
        seeded_session,
        queue_item,
        apartment_92.id,
        check_in=datetime.date(2026, 8, 14),
        check_out=datetime.date(2026, 8, 18),
    )

    assert reservation.apartment_id == apartment_92.id
    assert reservation.check_in == datetime.date(2026, 8, 14)
    assert reservation.check_out == datetime.date(2026, 8, 18)
    assert queue_item.status == ImportItemStatus.RESOLVED
    assert queue_item.resolved_reservation_id == reservation.id


def test_resolving_without_check_out_anywhere_raises(seeded_session):
    outcome = process_kamm_booking_notification(seeded_session, REAL_KAMM_EMAIL)
    queue_item = outcome.queue_item
    apartment_92 = _apartment(seeded_session, "92")

    try:
        resolve_unmatched_import_item(seeded_session, queue_item, apartment_92.id)
        assert False, "expected a ValueError for a missing check_out"
    except ValueError:
        pass
