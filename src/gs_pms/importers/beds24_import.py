"""Applies a parsed Beds24 booking webhook to the database - the same
create/update/cancel pipeline iCal and Gmail already feed
(availability.upsert_reservation_from_external), or the same unmatched-item
review queue KAMM/Airbnb already use when the booking can't be placed on an
apartment yet. See channel_manager/beds24.py for the parsing step this
consumes.
"""

from __future__ import annotations

import dataclasses
import enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.availability import ReservationConflictError, upsert_reservation_from_external
from gs_pms.channel_manager.base import NormalizedBookingEvent, UnmappedBookingEvent
from gs_pms.domain.enums import Channel, ImportItemStatus
from gs_pms.domain.models import Reservation, UnmatchedImportItem
from gs_pms.guests import get_or_create_guest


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
        return _queue_for_review(session, event)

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
