"""Orchestrates Airbnb confirmation email handling: parse -> match -> enrich or flag.

Design decision (from a real conversation with the property manager, 2026-08-15):
Booking is the primary source of occupancy - most reservations live there, and the
apartments that list on both channels have their calendars synced so Airbnb mirrors
Booking's blocks. So an Airbnb-channel event is not treated as an independent
reservation to book; instead, Airbnb's much richer confirmation email is used to
*enrich* whatever reservation already exists for those exact dates (guest name,
price, commission) - or, only when genuinely nothing exists yet for those dates, to
flag a new, Airbnb-only booking for an operator to assign to an apartment.

Deliberately matches on EXACT check_in/check_out dates only, never listing title
text: title matching is fragile (typos, listing renames, similarly-named
apartments), while an exact date match against reservations already known to the
system is not guessable, only real. If more than one reservation shares the exact
dates (rare, but possible with the shared G2/G6 inventory), that's also routed to
manual review rather than guessed.
"""

from __future__ import annotations

import dataclasses
import datetime
import decimal
import enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.domain.enums import Channel, ImportItemStatus, ReservationStatus
from gs_pms.domain.models import Reservation, UnmatchedImportItem
from gs_pms.guests import get_or_create_guest
from gs_pms.importers.airbnb_email import ParsedAirbnbConfirmation, parse_airbnb_confirmation_email


class AirbnbImportStatus(str, enum.Enum):
    ENRICHED = "ENRICHED"
    QUEUED_FOR_REVIEW = "QUEUED_FOR_REVIEW"
    SKIPPED = "SKIPPED"


@dataclasses.dataclass
class AirbnbImportOutcome:
    status: AirbnbImportStatus
    reason: str
    reservation: Reservation | None = None
    queue_item: UnmatchedImportItem | None = None


def process_airbnb_confirmation_email(
    session: Session, subject: str, body: str, received_at: datetime.datetime
) -> AirbnbImportOutcome:
    parsed = parse_airbnb_confirmation_email(subject, body, received_at)

    if not parsed.confirmation_code:
        return AirbnbImportOutcome(
            status=AirbnbImportStatus.SKIPPED,
            reason="Could not find a confirmation code in this email - skipped.",
        )

    if not parsed.check_in or not parsed.check_out:
        return _queue_for_review(
            session,
            parsed,
            reason="Could not read check-in/check-out dates from this email - needs manual review.",
        )

    matches = _find_active_reservations_by_dates(session, parsed.check_in, parsed.check_out)

    if len(matches) == 1:
        reservation = _enrich_reservation(session, matches[0], parsed)
        return AirbnbImportOutcome(
            status=AirbnbImportStatus.ENRICHED,
            reason=f"Matched by exact dates to an existing {matches[0].channel.value} reservation.",
            reservation=reservation,
        )

    if len(matches) > 1:
        return _queue_for_review(
            session,
            parsed,
            reason=(
                f"{len(matches)} active reservations share these exact dates - "
                "needs manual review to pick the right one."
            ),
        )

    return _queue_for_review(
        session,
        parsed,
        reason=(
            "No existing reservation has these exact dates - likely an Airbnb-only booking "
            "that hasn't appeared elsewhere yet. Assign it to an apartment to create it."
        ),
    )


def _find_active_reservations_by_dates(
    session: Session, check_in: datetime.date, check_out: datetime.date
) -> list[Reservation]:
    stmt = select(Reservation).where(
        Reservation.status == ReservationStatus.ACTIVE,
        Reservation.check_in == check_in,
        Reservation.check_out == check_out,
    )
    return list(session.execute(stmt).scalars().all())


def _enrich_reservation(
    session: Session, reservation: Reservation, parsed: ParsedAirbnbConfirmation
) -> Reservation:
    """Fills in details Airbnb's email has that the matched reservation may not.

    Never touches channel or external_reservation_id - those are the matched
    reservation's identity for its own source (e.g. Booking's iCal sync); this
    is enrichment, not a channel switch.
    """
    if parsed.guest_name:
        reservation.guest_id = get_or_create_guest(session, parsed.guest_name).id

    if parsed.total_price:
        reservation.price = decimal.Decimal(parsed.total_price)
    if parsed.commission:
        reservation.commission = decimal.Decimal(parsed.commission)
    if parsed.currency:
        reservation.currency = parsed.currency

    note = f"Confirmed by Airbnb email (confirmation code {parsed.confirmation_code})."
    if not reservation.notes or note not in reservation.notes:
        reservation.notes = f"{reservation.notes}\n{note}" if reservation.notes else note

    session.flush()

    return reservation


def _queue_for_review(
    session: Session, parsed: ParsedAirbnbConfirmation, *, reason: str
) -> AirbnbImportOutcome:
    existing = session.execute(
        select(UnmatchedImportItem).where(
            UnmatchedImportItem.channel == Channel.AIRBNB,
            UnmatchedImportItem.external_reservation_id == parsed.confirmation_code,
        )
    ).scalar_one_or_none()

    price = decimal.Decimal(parsed.total_price) if parsed.total_price else None
    commission = decimal.Decimal(parsed.commission) if parsed.commission else None

    if existing is not None:
        if existing.status == ImportItemStatus.PENDING:
            existing.check_in = parsed.check_in or existing.check_in
            existing.check_out = parsed.check_out or existing.check_out
            existing.guest_name = parsed.guest_name or existing.guest_name
            existing.price = price or existing.price
            existing.commission = commission or existing.commission
            existing.currency = parsed.currency or existing.currency
            existing.raw_source_text = parsed.raw_text
            existing.reason = reason
            session.flush()
        return AirbnbImportOutcome(
            status=AirbnbImportStatus.QUEUED_FOR_REVIEW, reason=reason, queue_item=existing
        )

    item = UnmatchedImportItem(
        channel=Channel.AIRBNB,
        external_reservation_id=parsed.confirmation_code,
        check_in=parsed.check_in,
        check_out=parsed.check_out,
        guest_name=parsed.guest_name,
        raw_source_text=parsed.raw_text,
        price=price,
        commission=commission,
        currency=parsed.currency,
        reason=reason,
        status=ImportItemStatus.PENDING,
    )
    session.add(item)
    session.flush()

    return AirbnbImportOutcome(
        status=AirbnbImportStatus.QUEUED_FOR_REVIEW, reason=reason, queue_item=item
    )
