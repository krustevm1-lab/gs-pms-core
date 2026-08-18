import datetime
import decimal

import pytest
from sqlalchemy import select

from gs_pms.availability import (
    ReservationConflictError,
    cancel_reservation,
    create_reservation,
    find_conflicts,
    is_apartment_available,
    upsert_reservation_from_external,
)
from gs_pms.domain.enums import Channel, SyncAction
from gs_pms.domain.models import Apartment


def _get_apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_checkout_day_is_not_occupied(seeded_session):
    """10 Aug -> 15 Aug leaves the 15th free for a same-day check-in."""
    a5 = _get_apartment(seeded_session, "A5")

    create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 8, 10),
        check_out=datetime.date(2026, 8, 15),
    )

    assert is_apartment_available(
        seeded_session, a5.id, datetime.date(2026, 8, 15), datetime.date(2026, 8, 18)
    )


def test_price_commission_currency_are_stored(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    reservation = create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 8, 10),
        check_out=datetime.date(2026, 8, 15),
        price=decimal.Decimal("450.00"),
        commission=decimal.Decimal("45.00"),
        currency="BGN",
    )

    assert reservation.price == decimal.Decimal("450.00")
    assert reservation.commission == decimal.Decimal("45.00")
    assert reservation.currency == "BGN"


def test_price_commission_default_to_none(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    reservation = create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 8, 10),
        check_out=datetime.date(2026, 8, 15),
    )

    assert reservation.price is None
    assert reservation.commission is None
    assert reservation.currency is None


def test_booking_and_airbnb_reservations_start_paid(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    booking = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 8, 10), check_out=datetime.date(2026, 8, 15),
    )
    seeded_session.commit()

    airbnb = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.AIRBNB,
        check_in=datetime.date(2026, 9, 10), check_out=datetime.date(2026, 9, 15),
    )

    assert booking.paid is True
    assert airbnb.paid is True


def test_direct_reservation_starts_unpaid(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 8, 10), check_out=datetime.date(2026, 8, 15),
    )

    assert reservation.paid is False


def test_overlapping_stay_is_a_conflict(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 8, 10),
        check_out=datetime.date(2026, 8, 15),
    )

    with pytest.raises(ReservationConflictError):
        create_reservation(
            seeded_session,
            apartment_id=a5.id,
            channel=Channel.DIRECT,
            check_in=datetime.date(2026, 8, 14),
            check_out=datetime.date(2026, 8, 20),
        )


def test_cancelled_reservation_does_not_block_availability(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    reservation = create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 8, 10),
        check_out=datetime.date(2026, 8, 15),
    )

    cancel_reservation(seeded_session, reservation, reason="Guest cancelled.")

    assert is_apartment_available(
        seeded_session, a5.id, datetime.date(2026, 8, 10), datetime.date(2026, 8, 15)
    )
    assert reservation.status.value == "CANCELLED"
    assert reservation.cancelled_at is not None


def test_conflicts_are_reported_not_hidden(seeded_session):
    a5 = _get_apartment(seeded_session, "A5")

    create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 8, 10),
        check_out=datetime.date(2026, 8, 15),
    )

    conflicts = find_conflicts(
        seeded_session, a5.id, datetime.date(2026, 8, 12), datetime.date(2026, 8, 13)
    )

    assert len(conflicts) == 1


def test_repeat_sync_of_same_external_id_does_not_duplicate(seeded_session):
    c22 = _get_apartment(seeded_session, "C22")

    reservation_1, action_1 = upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-123",
        apartment_id=c22.id,
        check_in=datetime.date(2026, 9, 1),
        check_out=datetime.date(2026, 9, 5),
    )

    reservation_2, action_2 = upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-123",
        apartment_id=c22.id,
        check_in=datetime.date(2026, 9, 1),
        check_out=datetime.date(2026, 9, 5),
    )

    assert action_1 == SyncAction.CREATED
    assert action_2 == SyncAction.NO_CHANGE
    assert reservation_1.id == reservation_2.id


def test_sync_updates_dates_when_source_changes_them(seeded_session):
    c22 = _get_apartment(seeded_session, "C22")

    reservation, _ = upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-999",
        apartment_id=c22.id,
        check_in=datetime.date(2026, 9, 1),
        check_out=datetime.date(2026, 9, 5),
    )

    updated, action = upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-999",
        apartment_id=c22.id,
        check_in=datetime.date(2026, 9, 2),
        check_out=datetime.date(2026, 9, 6),
    )

    assert action == SyncAction.UPDATED
    assert updated.id == reservation.id
    assert updated.check_in == datetime.date(2026, 9, 2)


def test_sync_cancellation_is_a_state_transition(seeded_session):
    c22 = _get_apartment(seeded_session, "C22")

    reservation, _ = upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-CANCEL",
        apartment_id=c22.id,
        check_in=datetime.date(2026, 9, 1),
        check_out=datetime.date(2026, 9, 5),
    )

    cancelled, action = upsert_reservation_from_external(
        seeded_session,
        channel=Channel.BOOKING,
        external_reservation_id="BOOKING-CANCEL",
        apartment_id=c22.id,
        check_in=datetime.date(2026, 9, 1),
        check_out=datetime.date(2026, 9, 5),
        cancelled=True,
    )

    assert action == SyncAction.CANCELLED
    assert cancelled.id == reservation.id
    assert cancelled.status.value == "CANCELLED"

    # The record survives for audit; it is not deleted.
    assert seeded_session.get(type(reservation), reservation.id) is not None
