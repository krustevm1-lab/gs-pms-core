import datetime

import pytest
from sqlalchemy import select

from gs_pms.availability import create_reservation
from gs_pms.direct_booking import (
    BookingRequestError,
    approve_booking_request,
    reject_booking_request,
    search_available_apartments,
    submit_booking_request,
)
from gs_pms.domain.enums import BookingRequestStatus, Channel, ReservationStatus
from gs_pms.domain.models import Apartment, AuditLogEntry, DirectBookingRequest


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


CHECK_IN = datetime.date(2026, 9, 1)
CHECK_OUT = datetime.date(2026, 9, 5)


def test_search_excludes_apartments_with_a_conflicting_reservation(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=CHECK_IN, check_out=CHECK_OUT,
    )
    seeded_session.commit()

    available = search_available_apartments(seeded_session, CHECK_IN, CHECK_OUT)

    assert a5.id not in [a.id for a in available]


def test_search_includes_apartments_with_no_overlap(seeded_session):
    available = search_available_apartments(seeded_session, CHECK_IN, CHECK_OUT)

    codes = {a.code for a in available}
    assert "A5" in codes


def test_search_rejects_invalid_date_range(seeded_session):
    with pytest.raises(BookingRequestError):
        search_available_apartments(seeded_session, CHECK_OUT, CHECK_IN)


def test_submit_creates_a_pending_request(seeded_session):
    a5 = _apartment(seeded_session, "A5")

    request = submit_booking_request(
        seeded_session,
        apartment_id=a5.id,
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
        guest_name="  Ivo Petrov  ",
        guest_phone=" +359888123456 ",
        guest_email="",
        notes="  ",
    )

    assert request.status == BookingRequestStatus.PENDING
    assert request.guest_name == "Ivo Petrov"
    assert request.guest_phone == "+359888123456"
    assert request.guest_email is None
    assert request.notes is None


def test_submit_rejects_unknown_apartment(seeded_session):
    with pytest.raises(BookingRequestError):
        submit_booking_request(
            seeded_session, apartment_id="does-not-exist", check_in=CHECK_IN, check_out=CHECK_OUT,
            guest_name="Ivo Petrov", guest_phone=None, guest_email=None, notes=None,
        )


def test_submit_rejects_dates_no_longer_available(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=CHECK_IN, check_out=CHECK_OUT,
    )
    seeded_session.commit()

    with pytest.raises(BookingRequestError):
        submit_booking_request(
            seeded_session, apartment_id=a5.id, check_in=CHECK_IN, check_out=CHECK_OUT,
            guest_name="Ivo Petrov", guest_phone=None, guest_email=None, notes=None,
        )


def test_submit_rejects_blank_guest_name(seeded_session):
    a5 = _apartment(seeded_session, "A5")

    with pytest.raises(BookingRequestError):
        submit_booking_request(
            seeded_session, apartment_id=a5.id, check_in=CHECK_IN, check_out=CHECK_OUT,
            guest_name="   ", guest_phone=None, guest_email=None, notes=None,
        )


def test_approve_creates_a_real_direct_reservation(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    request = submit_booking_request(
        seeded_session, apartment_id=a5.id, check_in=CHECK_IN, check_out=CHECK_OUT,
        guest_name="Ivo Petrov", guest_phone=None, guest_email=None, notes=None,
    )

    reservation = approve_booking_request(seeded_session, request, actor="Admin")

    assert reservation.channel == Channel.DIRECT
    assert reservation.status == ReservationStatus.ACTIVE
    assert reservation.apartment_id == a5.id
    assert reservation.guest.full_name == "Ivo Petrov"

    assert request.status == BookingRequestStatus.APPROVED
    assert request.resolved_reservation_id == reservation.id

    entry = seeded_session.execute(select(AuditLogEntry)).scalars().one()
    assert entry.action.value == "BOOKING_REQUEST_APPROVED"
    assert entry.actor == "Admin"


def test_approve_twice_is_rejected(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    request = submit_booking_request(
        seeded_session, apartment_id=a5.id, check_in=CHECK_IN, check_out=CHECK_OUT,
        guest_name="Ivo Petrov", guest_phone=None, guest_email=None, notes=None,
    )
    approve_booking_request(seeded_session, request, actor="Admin")

    with pytest.raises(BookingRequestError):
        approve_booking_request(seeded_session, request, actor="Admin")


def test_approve_fails_if_a_conflict_appeared_since_submission(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    request = submit_booking_request(
        seeded_session, apartment_id=a5.id, check_in=CHECK_IN, check_out=CHECK_OUT,
        guest_name="Ivo Petrov", guest_phone=None, guest_email=None, notes=None,
    )
    # Someone else's reservation lands on the same dates before this gets approved.
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=CHECK_IN, check_out=CHECK_OUT,
    )
    seeded_session.commit()

    with pytest.raises(BookingRequestError):
        approve_booking_request(seeded_session, request, actor="Admin")

    assert request.status == BookingRequestStatus.PENDING


def test_reject_marks_the_request_rejected_and_records_audit(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    request = submit_booking_request(
        seeded_session, apartment_id=a5.id, check_in=CHECK_IN, check_out=CHECK_OUT,
        guest_name="Ivo Petrov", guest_phone=None, guest_email=None, notes=None,
    )

    rejected = reject_booking_request(seeded_session, request, actor="Manager", reason="Fully booked already.")

    assert rejected.status == BookingRequestStatus.REJECTED
    assert rejected.notes == "Fully booked already."

    entry = seeded_session.execute(select(AuditLogEntry)).scalars().one()
    assert entry.action.value == "BOOKING_REQUEST_REJECTED"
    assert entry.actor == "Manager"


def test_reject_twice_is_rejected(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    request = submit_booking_request(
        seeded_session, apartment_id=a5.id, check_in=CHECK_IN, check_out=CHECK_OUT,
        guest_name="Ivo Petrov", guest_phone=None, guest_email=None, notes=None,
    )
    reject_booking_request(seeded_session, request, actor="Manager")

    with pytest.raises(BookingRequestError):
        reject_booking_request(seeded_session, request, actor="Manager")
