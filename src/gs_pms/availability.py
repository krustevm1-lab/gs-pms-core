"""Deterministic availability / conflict / duplicate-detection engine.

Core rule: reservation intervals are half-open [check_in, check_out).
The check-out date is never an occupied night, so a reservation ending on
2026-08-15 and another starting on 2026-08-15 do NOT conflict.
"""

from __future__ import annotations

import datetime
import decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.domain.enums import Channel, ReservationStatus, SyncAction
from gs_pms.domain.models import Reservation
from gs_pms.guests import get_or_create_guest


class ReservationConflictError(Exception):
    def __init__(self, conflicts: list[Reservation]):
        self.conflicts = conflicts
        super().__init__(
            f"{len(conflicts)} conflicting active reservation(s) for this apartment/date range."
        )


def intervals_overlap(
    check_in_a: datetime.date,
    check_out_a: datetime.date,
    check_in_b: datetime.date,
    check_out_b: datetime.date,
) -> bool:
    """[check_in, check_out) overlap test. Touching at the boundary is NOT an overlap."""
    return check_in_a < check_out_b and check_in_b < check_out_a


def find_conflicts(
    session: Session,
    apartment_id: str,
    check_in: datetime.date,
    check_out: datetime.date,
    exclude_reservation_id: str | None = None,
) -> list[Reservation]:
    stmt = select(Reservation).where(
        Reservation.apartment_id == apartment_id,
        Reservation.status == ReservationStatus.ACTIVE,
    )

    if exclude_reservation_id is not None:
        stmt = stmt.where(Reservation.id != exclude_reservation_id)

    candidates = session.execute(stmt).scalars().all()

    return [
        candidate
        for candidate in candidates
        if intervals_overlap(check_in, check_out, candidate.check_in, candidate.check_out)
    ]


def is_apartment_available(
    session: Session,
    apartment_id: str,
    check_in: datetime.date,
    check_out: datetime.date,
    exclude_reservation_id: str | None = None,
) -> bool:
    return not find_conflicts(session, apartment_id, check_in, check_out, exclude_reservation_id)


def create_reservation(
    session: Session,
    *,
    apartment_id: str,
    channel: Channel,
    check_in: datetime.date,
    check_out: datetime.date,
    external_reservation_id: str | None = None,
    guest_id: str | None = None,
    negotiated_by: str | None = None,
    notes: str | None = None,
    shared_inventory_group_id: str | None = None,
    price: decimal.Decimal | None = None,
    commission: decimal.Decimal | None = None,
    currency: str | None = None,
    exclude_reservation_id: str | None = None,
) -> Reservation:
    """exclude_reservation_id lets a caller create a reservation inside a
    date range it already knows overlaps exactly one other active
    reservation on purpose (see beds24_import.py's placeholder carve-out) -
    every other active reservation is still checked normally."""
    conflicts = find_conflicts(
        session, apartment_id, check_in, check_out, exclude_reservation_id=exclude_reservation_id
    )

    if conflicts:
        raise ReservationConflictError(conflicts)

    reservation = Reservation(
        apartment_id=apartment_id,
        channel=channel,
        check_in=check_in,
        check_out=check_out,
        external_reservation_id=external_reservation_id,
        guest_id=guest_id,
        negotiated_by=negotiated_by,
        notes=notes,
        shared_inventory_group_id=shared_inventory_group_id,
        price=price,
        commission=commission,
        currency=currency,
        status=ReservationStatus.ACTIVE,
        # Booking.com/Airbnb collect payment through the platform, so a
        # confirmed reservation on either channel is already paid for -
        # only DIRECT (cash/bank transfer arranged by staff) needs the
        # manual paid/amount_paid flow once money actually changes hands.
        paid=channel != Channel.DIRECT,
    )

    session.add(reservation)
    session.flush()

    return reservation


def cancel_reservation(session: Session, reservation: Reservation, *, reason: str | None = None) -> Reservation:
    """Cancellation is a state transition, never a delete (rule: audit trail must survive)."""
    if reservation.status == ReservationStatus.CANCELLED:
        return reservation

    reservation.status = ReservationStatus.CANCELLED
    reservation.cancelled_at = datetime.datetime.now(datetime.timezone.utc)

    if reason:
        reservation.notes = f"{reservation.notes}\n{reason}" if reservation.notes else reason

    session.flush()

    return reservation


def update_reservation_guest(
    session: Session, reservation: Reservation, guest_name: str | None
) -> Reservation:
    """Attaches/changes/clears who a reservation is for, after the fact.

    Most Booking/iCal-synced reservations arrive with no guest name at all
    (the feed never carries one) - this is how an operator fills one in
    once they actually know who's staying, e.g. from the Booking extranet.
    A blank/whitespace-only name clears the guest rather than creating one
    named "".
    """
    guest_name = (guest_name or "").strip()
    reservation.guest_id = get_or_create_guest(session, guest_name).id if guest_name else None

    session.flush()
    # The relationship attribute is cached independently of the FK scalar -
    # if .guest was already read once on this instance (the caller typically
    # reads it for a before/after audit comparison), assigning guest_id alone
    # leaves that cached value stale. Expire it so the next access re-queries.
    session.expire(reservation, ["guest"])

    return reservation


def upsert_reservation_from_external(
    session: Session,
    *,
    channel: Channel,
    external_reservation_id: str,
    apartment_id: str,
    check_in: datetime.date,
    check_out: datetime.date,
    cancelled: bool = False,
    guest_id: str | None = None,
    notes: str | None = None,
    price: decimal.Decimal | None = None,
    commission: decimal.Decimal | None = None,
    currency: str | None = None,
) -> tuple[Reservation, SyncAction]:
    """Idempotent sync entry point for importers (iCal / Gmail / etc).

    A single external reservation must never create more than one PMS
    reservation on repeat sync runs; this matches on (channel, external id).
    """
    existing = session.execute(
        select(Reservation).where(
            Reservation.channel == channel,
            Reservation.external_reservation_id == external_reservation_id,
        )
    ).scalar_one_or_none()

    if existing is None:
        if cancelled:
            # Nothing to cancel - and we don't materialize cancelled-on-arrival events.
            reservation = Reservation(
                apartment_id=apartment_id,
                channel=channel,
                check_in=check_in,
                check_out=check_out,
                external_reservation_id=external_reservation_id,
                guest_id=guest_id,
                notes=notes,
                status=ReservationStatus.CANCELLED,
                cancelled_at=datetime.datetime.now(datetime.timezone.utc),
            )
            session.add(reservation)
            session.flush()
            return reservation, SyncAction.CANCELLED

        reservation = create_reservation(
            session,
            apartment_id=apartment_id,
            channel=channel,
            check_in=check_in,
            check_out=check_out,
            external_reservation_id=external_reservation_id,
            guest_id=guest_id,
            notes=notes,
            price=price,
            commission=commission,
            currency=currency,
        )
        return reservation, SyncAction.CREATED

    if cancelled:
        if existing.status == ReservationStatus.CANCELLED:
            return existing, SyncAction.NO_CHANGE

        cancel_reservation(session, existing, reason="Cancelled upstream by source channel.")
        return existing, SyncAction.CANCELLED

    def _differs(new_value, current_value) -> bool:
        # A source only re-sends a field when it actually knows the value
        # (see the None-guarded writes below) - None here means "source is
        # silent on this field this time", not "clear it", so it can never
        # count as a change on its own.
        return new_value is not None and new_value != current_value

    changed = (
        existing.apartment_id != apartment_id
        or existing.check_in != check_in
        or existing.check_out != check_out
        or existing.status != ReservationStatus.ACTIVE
        or _differs(guest_id, existing.guest_id)
        or _differs(price, existing.price)
        or _differs(commission, existing.commission)
        or _differs(currency, existing.currency)
    )

    if not changed:
        return existing, SyncAction.NO_CHANGE

    if existing.apartment_id != apartment_id or existing.check_in != check_in or existing.check_out != check_out:
        conflicts = find_conflicts(
            session,
            apartment_id,
            check_in,
            check_out,
            exclude_reservation_id=existing.id,
        )

        if conflicts:
            raise ReservationConflictError(conflicts)

    existing.apartment_id = apartment_id
    existing.check_in = check_in
    existing.check_out = check_out
    existing.status = ReservationStatus.ACTIVE
    existing.cancelled_at = None

    if guest_id is not None:
        existing.guest_id = guest_id
    if price is not None:
        existing.price = price
    if commission is not None:
        existing.commission = commission
    if currency is not None:
        existing.currency = currency

    session.flush()

    return existing, SyncAction.UPDATED
