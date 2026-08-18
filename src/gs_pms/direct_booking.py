"""Business logic for the public guest-facing booking flow (/book).

A guest picks dates, sees which apartments are free, and submits a
DirectBookingRequest - always PENDING, never straight to a live
Reservation, since the public page collects no payment and anyone on the
internet can reach it (see DirectBookingRequest's docstring in
domain/models.py). An operator approves or rejects it from the Booking
Requests page, the same review motion as KAMM Review / Shared Queue.
"""

from __future__ import annotations

import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.audit import record_audit_event
from gs_pms.availability import ReservationConflictError, create_reservation, is_apartment_available
from gs_pms.domain.enums import AuditAction, BookingRequestStatus, Channel
from gs_pms.domain.models import Apartment, DirectBookingRequest, Reservation
from gs_pms.guests import get_or_create_guest


class BookingRequestError(Exception):
    """Raised when a request can't be submitted or approved as asked - the
    dates stopped being available (someone else booked first), the request
    was already resolved, etc. Always a 4xx at the API layer, never a
    server crash."""


def search_available_apartments(
    session: Session, check_in: datetime.date, check_out: datetime.date
) -> list[Apartment]:
    if check_out <= check_in:
        raise BookingRequestError("Check-out must be after check-in.")

    stmt = select(Apartment).options(selectinload(Apartment.organization)).order_by(Apartment.code)
    apartments = session.execute(stmt).scalars().all()

    return [a for a in apartments if is_apartment_available(session, a.id, check_in, check_out)]


def submit_booking_request(
    session: Session,
    *,
    apartment_id: str,
    check_in: datetime.date,
    check_out: datetime.date,
    guest_name: str,
    guest_phone: str | None,
    guest_email: str | None,
    notes: str | None,
) -> DirectBookingRequest:
    if check_out <= check_in:
        raise BookingRequestError("Check-out must be after check-in.")

    apartment = session.get(Apartment, apartment_id)
    if apartment is None:
        raise BookingRequestError("That apartment doesn't exist.")

    # Re-checked here, not just trusted from whatever the guest saw on the
    # search results a few clicks ago - someone else could have taken the
    # dates in between.
    if not is_apartment_available(session, apartment_id, check_in, check_out):
        raise BookingRequestError("Those dates are no longer available for this apartment.")

    guest_name = guest_name.strip()
    if not guest_name:
        raise BookingRequestError("A guest name is required.")

    request = DirectBookingRequest(
        apartment_id=apartment_id,
        check_in=check_in,
        check_out=check_out,
        guest_name=guest_name,
        guest_phone=(guest_phone or "").strip() or None,
        guest_email=(guest_email or "").strip() or None,
        notes=(notes or "").strip() or None,
    )
    session.add(request)
    session.commit()

    return request


def approve_booking_request(
    session: Session, request: DirectBookingRequest, *, actor: str
) -> Reservation:
    if request.status != BookingRequestStatus.PENDING:
        raise BookingRequestError("This request has already been resolved.")

    guest = get_or_create_guest(session, request.guest_name)

    try:
        reservation = create_reservation(
            session,
            apartment_id=request.apartment_id,
            channel=Channel.DIRECT,
            check_in=request.check_in,
            check_out=request.check_out,
            guest_id=guest.id,
            notes=request.notes,
        )
    except ReservationConflictError as exc:
        raise BookingRequestError(
            "These dates are no longer available - a conflicting reservation was "
            "created since this request came in."
        ) from exc

    request.status = BookingRequestStatus.APPROVED
    request.resolved_reservation_id = reservation.id

    record_audit_event(
        session,
        action=AuditAction.BOOKING_REQUEST_APPROVED,
        entity_type="DirectBookingRequest",
        entity_id=request.id,
        summary=(
            f"Approved direct booking request for {request.apartment.code} "
            f"({request.check_in} -> {request.check_out}), guest {request.guest_name}."
        ),
        actor=actor,
    )
    session.commit()

    return reservation


def reject_booking_request(
    session: Session, request: DirectBookingRequest, *, actor: str, reason: str | None = None
) -> DirectBookingRequest:
    if request.status != BookingRequestStatus.PENDING:
        raise BookingRequestError("This request has already been resolved.")

    request.status = BookingRequestStatus.REJECTED
    if reason:
        request.notes = f"{request.notes}\n{reason}" if request.notes else reason

    record_audit_event(
        session,
        action=AuditAction.BOOKING_REQUEST_REJECTED,
        entity_type="DirectBookingRequest",
        entity_id=request.id,
        summary=(
            f"Rejected direct booking request for {request.apartment.code} "
            f"({request.check_in} -> {request.check_out}), guest {request.guest_name}."
        ),
        actor=actor,
    )
    session.commit()

    return request
