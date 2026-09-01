"""Applies a parsed Beds24 booking webhook to the database - the same
create/update/cancel pipeline iCal and Gmail already feed
(availability.upsert_reservation_from_external), or the same unmatched-item
review queue KAMM/Airbnb already use when the booking can't be placed on an
apartment yet. See channel_manager/beds24.py for the parsing step this
consumes.
"""

from __future__ import annotations

import dataclasses
import datetime
import enum
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.audit import record_audit_event
from gs_pms.availability import (
    ReservationConflictError,
    cancel_reservation,
    create_reservation,
    find_conflicts,
    upsert_reservation_from_external,
)
from gs_pms.channel_manager.base import NormalizedBookingEvent, UnmappedBookingEvent
from gs_pms.domain.enums import AuditAction, ImportItemStatus, ReservationStatus
from gs_pms.domain.models import Apartment, Reservation, UnmatchedImportItem
from gs_pms.guests import get_or_create_guest
from gs_pms.importers.kamm_import import resolve_unmatched_import_item

# Which physical apartments a Beds24 KAMM room type actually covers, in the
# order to try them - kept in sync with the same mapping in KammReview.tsx
# and Calendar.tsx. Love and Presidential are the same 4 apartments marketed
# under two listing names (see gs-pms-kamm-quantities-decision memory), so
# both map to the same set.
KAMM_ROOM_TYPE_APARTMENT_CODES = {
    "One-Bedroom Apartment": ["28", "29"],
    "Love Apartment": ["76", "77", "78", "92"],
    "Presidential Top Floor Apartment": ["76", "77", "78", "92"],
}


class Beds24WebhookOutcome(str, enum.Enum):
    APPLIED = "APPLIED"
    QUEUED_FOR_REVIEW = "QUEUED_FOR_REVIEW"
    CONFLICT = "CONFLICT"
    REJECTED = "REJECTED"


@dataclasses.dataclass
class Beds24WebhookResult:
    outcome: Beds24WebhookOutcome
    detail: str
    reservation: Reservation | None = None
    queue_item: UnmatchedImportItem | None = None


def apply_beds24_event(
    session: Session, event: NormalizedBookingEvent | UnmappedBookingEvent
) -> Beds24WebhookResult:
    if isinstance(event, UnmappedBookingEvent):
        result = _queue_for_review(session, event)
        return _maybe_auto_place_kamm(session, result)

    if not event.cancelled:
        existing = _find_exact_match(session, event.apartment_id, event.check_in, event.check_out)
        if existing is not None and existing.external_reservation_id != event.external_reservation_id:
            _enrich_reservation(session, existing, event)
            return Beds24WebhookResult(
                outcome=Beds24WebhookOutcome.APPLIED,
                detail=(
                    f"Enriched existing reservation ({existing.channel.value}/"
                    f"{existing.external_reservation_id}) with Beds24 booking "
                    f"{event.external_reservation_id} - same apartment, same exact dates, "
                    "so treated as the same real stay rather than a new one."
                ),
                reservation=existing,
            )

        placeholder = _find_containing_placeholder(session, event.apartment_id, event.check_in, event.check_out)
        if placeholder is not None:
            try:
                carved = _carve_out_from_placeholder(session, placeholder, event)
            except ReservationConflictError:
                pass  # something else also overlaps - fall through to the normal conflict path below
            else:
                return Beds24WebhookResult(
                    outcome=Beds24WebhookOutcome.APPLIED,
                    detail=(
                        f"Carved Beds24 booking {event.external_reservation_id} out of a wider "
                        f"unassigned placeholder ({placeholder.channel.value}/"
                        f"{placeholder.external_reservation_id}) that turned out to cover more than "
                        "one real stay."
                    ),
                    reservation=carved,
                )

    guest_id = get_or_create_guest(session, event.guest_name).id if event.guest_name else None

    try:
        reservation, _action = upsert_reservation_from_external(
            session,
            channel=event.channel,
            external_reservation_id=event.external_reservation_id,
            apartment_id=event.apartment_id,
            check_in=event.check_in,
            check_out=event.check_out,
            cancelled=event.cancelled,
            guest_id=guest_id,
            notes="Booked via Beds24.",
            price=event.price,
            commission=event.commission,
            currency=event.currency,
        )
    except ReservationConflictError as exc:
        return Beds24WebhookResult(
            outcome=Beds24WebhookOutcome.CONFLICT,
            detail=(
                f"Beds24 booking {event.external_reservation_id} conflicts with "
                f"{len(exc.conflicts)} existing active reservation(s) on this apartment - "
                "needs manual review."
            ),
        )

    return Beds24WebhookResult(
        outcome=Beds24WebhookOutcome.APPLIED,
        detail=f"Applied Beds24 booking {event.external_reservation_id}.",
        reservation=reservation,
    )


def _find_exact_match(
    session: Session, apartment_id: str, check_in: datetime.date, check_out: datetime.date
) -> Reservation | None:
    """Same apartment, same exact dates as an already-active reservation -
    virtually certainly the same real stay, first recorded by some other
    source (iCal, Gmail) before Beds24 knew about it. Matches on exact dates
    only, never channel or listing text - same deliberate rule
    airbnb_email_import.py already uses, for the same reason (a coincidental
    overlap is far more dangerous to guess wrong than to flag)."""
    stmt = select(Reservation).where(
        Reservation.apartment_id == apartment_id,
        Reservation.status == ReservationStatus.ACTIVE,
        Reservation.check_in == check_in,
        Reservation.check_out == check_out,
    )
    return session.execute(stmt).scalar_one_or_none()


def _find_containing_placeholder(
    session: Session, apartment_id: str, check_in: datetime.date, check_out: datetime.date
) -> Reservation | None:
    """An active, guest-less reservation whose range strictly contains the
    incoming booking's dates - a coarse block (a merged run of consecutive
    guest stays iCal only exposed as one continuous "unavailable" span, or
    an owner closure later partially reopened) that a real Beds24 booking
    has now shown to actually be narrower, or to contain a real stay,
    than what was originally recorded.

    guest_id IS NULL is the safety gate: a reservation with a real assigned
    guest is never a "coarse" placeholder, so it's never touched here -
    only routes that already ran through _find_exact_match/_enrich or a
    genuine independent booking would have set that. Requires exactly one
    match; more than one candidate is too ambiguous to guess, same
    conservative rule as everywhere else in this module.
    """
    stmt = select(Reservation).where(
        Reservation.apartment_id == apartment_id,
        Reservation.status == ReservationStatus.ACTIVE,
        Reservation.guest_id.is_(None),
        Reservation.check_in <= check_in,
        Reservation.check_out >= check_out,
    )
    candidates = session.execute(stmt).scalars().all()
    # Excludes an exact-range match - that's handled (and enriched) earlier.
    candidates = [c for c in candidates if not (c.check_in == check_in and c.check_out == check_out)]

    return candidates[0] if len(candidates) == 1 else None


def _carve_out_from_placeholder(
    session: Session, placeholder: Reservation, event: NormalizedBookingEvent
) -> Reservation:
    """Creates the accurate Beds24 reservation for event's exact dates,
    then shrinks/splits/cancels whatever's left of the placeholder so the
    two never double-count the same nights. Raises ReservationConflictError
    (uncaught here, left for the caller) if something other than the
    placeholder itself also overlaps - carving is only attempted when the
    placeholder is the sole explanation for the overlap.
    """
    guest_id = get_or_create_guest(session, event.guest_name).id if event.guest_name else None

    new_reservation = create_reservation(
        session,
        apartment_id=event.apartment_id,
        channel=event.channel,
        external_reservation_id=event.external_reservation_id,
        check_in=event.check_in,
        check_out=event.check_out,
        guest_id=guest_id,
        notes="Booked via Beds24 (carved out of a wider placeholder).",
        price=event.price,
        commission=event.commission,
        currency=event.currency,
        exclude_reservation_id=placeholder.id,
    )

    left_start, left_end = placeholder.check_in, event.check_in
    right_start, right_end = event.check_out, placeholder.check_out
    has_left = left_start < left_end
    has_right = right_start < right_end

    if has_left and has_right:
        placeholder.check_out = left_end
        session.add(
            Reservation(
                apartment_id=placeholder.apartment_id,
                channel=placeholder.channel,
                external_reservation_id=f"{placeholder.external_reservation_id}-remainder-{uuid.uuid4().hex[:8]}",
                check_in=right_start,
                check_out=right_end,
                status=ReservationStatus.ACTIVE,
                notes=placeholder.notes,
                paid=placeholder.paid,
            )
        )
    elif has_left:
        placeholder.check_out = left_end
    elif has_right:
        placeholder.check_in = right_start
    else:
        cancel_reservation(
            session, placeholder, reason="Fully replaced by accurate Beds24 booking(s)."
        )

    session.flush()
    return new_reservation


def _enrich_reservation(session: Session, reservation: Reservation, event: NormalizedBookingEvent) -> None:
    """Fills in details Beds24 has that the matched reservation may not.

    Never touches external_reservation_id - that stays as the matched
    reservation's identity for whatever source created it first, so a
    repeat sync keeps matching the same row.

    Channel is the one exception (confirmed 2026-09-01: a guest's real
    Booking.com stay sat tagged AIRBNB because an anonymous, nameless
    Airbnb iCal block - "several apartments have Booking and Airbnb
    calendars synced together" per ical.py's own docstring - happened to
    exist for the same exact dates before Beds24 ever confirmed it).
    Unlike airbnb_email_import's same-named enrichment (always Airbnb
    enriching Airbnb, so there's no channel to correct), Beds24 pulls
    directly from the OTA's own reservation system and is authoritative
    about which channel actually sold a stay - trust it over whichever
    iCal feed happened to produce the coarse placeholder first.
    """
    if event.channel != reservation.channel:
        reservation.channel = event.channel

    if event.guest_name:
        reservation.guest_id = get_or_create_guest(session, event.guest_name).id
    if event.price is not None:
        reservation.price = event.price
    if event.commission is not None:
        reservation.commission = event.commission
    if event.currency:
        reservation.currency = event.currency

    note = f"Confirmed by Beds24 (booking {event.external_reservation_id})."
    if not reservation.notes or note not in reservation.notes:
        reservation.notes = f"{reservation.notes}\n{note}" if reservation.notes else note

    session.flush()


def _queue_for_review(session: Session, event: UnmappedBookingEvent) -> Beds24WebhookResult:
    if event.channel is None or event.provider_booking_id is None:
        # No Channel to key the queue item on (an OTA we don't support at
        # all yet) - nothing structured to do with this beyond rejecting it
        # visibly, same as an importer skipping an event it can't safely
        # dedupe (see importers/ical.py).
        return Beds24WebhookResult(outcome=Beds24WebhookOutcome.REJECTED, detail=event.reason)

    external_id = f"beds24-{event.provider_booking_id}"

    existing = session.execute(
        select(UnmatchedImportItem).where(
            UnmatchedImportItem.channel == event.channel,
            UnmatchedImportItem.external_reservation_id == external_id,
        )
    ).scalar_one_or_none()

    if existing is not None and existing.status == ImportItemStatus.PENDING:
        existing.check_in = event.check_in or existing.check_in
        existing.check_out = event.check_out or existing.check_out
        existing.guest_name = event.guest_name or existing.guest_name
        existing.price = event.price or existing.price
        existing.commission = event.commission or existing.commission
        existing.room_type_label = event.room_type_label or existing.room_type_label
        existing.reason = event.reason
        session.flush()
        return Beds24WebhookResult(
            outcome=Beds24WebhookOutcome.QUEUED_FOR_REVIEW, detail=event.reason, queue_item=existing
        )

    item = UnmatchedImportItem(
        channel=event.channel,
        external_reservation_id=external_id,
        check_in=event.check_in,
        check_out=event.check_out,
        guest_name=event.guest_name,
        room_type_label=event.room_type_label,
        price=event.price,
        commission=event.commission,
        currency=event.currency,
        reason=event.reason,
        status=ImportItemStatus.PENDING,
    )
    session.add(item)
    session.flush()

    return Beds24WebhookResult(
        outcome=Beds24WebhookOutcome.QUEUED_FOR_REVIEW, detail=event.reason, queue_item=item
    )


def _find_available_kamm_apartment(
    session: Session,
    room_type_label: str | None,
    check_in: datetime.date | None,
    check_out: datetime.date | None,
) -> Apartment | None:
    codes = KAMM_ROOM_TYPE_APARTMENT_CODES.get(room_type_label or "")
    if not codes or check_in is None or check_out is None:
        return None

    apartments = {
        a.code: a
        for a in session.execute(select(Apartment).where(Apartment.code.in_(codes))).scalars().all()
    }

    for code in codes:
        apartment = apartments.get(code)
        if apartment is not None and not find_conflicts(session, apartment.id, check_in, check_out):
            return apartment

    return None


def _maybe_auto_place_kamm(session: Session, result: Beds24WebhookResult) -> Beds24WebhookResult:
    """Skips the review queue when the booked room type has a free apartment.

    Only fires for items just queued/updated by _queue_for_review above -
    Gmail-sourced KAMM items never get here (they carry no room_type_label,
    since Booking's notification email doesn't say which room type either).
    If every candidate apartment is taken, this leaves the item PENDING for
    a human exactly as before - the one case automation still can't resolve.
    Reuses resolve_unmatched_import_item, the exact function the manual
    "Resolve" button already calls, so "Reopen for review" undoes an
    auto-placement the same way it undoes a manual one.
    """
    item = result.queue_item
    if item is None or item.status != ImportItemStatus.PENDING:
        return result

    apartment = _find_available_kamm_apartment(session, item.room_type_label, item.check_in, item.check_out)
    if apartment is None:
        return result

    try:
        reservation = resolve_unmatched_import_item(
            session,
            item,
            apartment.id,
            check_in=item.check_in,
            check_out=item.check_out,
            guest_name=item.guest_name,
        )
    except (ValueError, ReservationConflictError):
        # A race between the availability check above and the actual
        # placement (e.g. another sync claimed the apartment in between) -
        # leave it queued for a human rather than raising through a webhook.
        return result

    record_audit_event(
        session,
        action=AuditAction.KAMM_ITEM_RESOLVED,
        entity_type="UnmatchedImportItem",
        entity_id=item.id,
        summary=(
            f"Auto-placed {item.channel.value} reservation {item.external_reservation_id} in "
            f"apartment {apartment.code} ({reservation.check_in} -> {reservation.check_out}) - "
            f"{item.room_type_label} had a free apartment."
        ),
        before_state="status=PENDING",
        after_state="status=RESOLVED",
        actor="GS PMS (auto-placement)",
    )

    return Beds24WebhookResult(
        outcome=Beds24WebhookOutcome.APPLIED,
        detail=f"Auto-placed in {apartment.code} - {item.room_type_label} had a free apartment.",
        reservation=reservation,
        queue_item=item,
    )
