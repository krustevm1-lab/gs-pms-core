"""Orchestrates KAMM Booking email import: parse -> match -> persist.

Ties booking_email.parse_booking_confirmation_email and
kamm_matching.match_kamm_apartment to the availability engine. Anything
that can't be unambiguously matched is queued as an UnmatchedImportItem for
an operator - never guessed.
"""

from __future__ import annotations

import dataclasses
import enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.availability import (
    ReservationConflictError,
    upsert_reservation_from_external,
)
from gs_pms.domain.enums import Channel, ImportItemStatus
from gs_pms.domain.models import Apartment, Reservation, UnmatchedImportItem
from gs_pms.importers.booking_email import ParsedBookingEmail, parse_booking_confirmation_email
from gs_pms.importers.kamm_matching import match_kamm_apartment


class KammImportStatus(str, enum.Enum):
    IMPORTED = "IMPORTED"
    QUEUED_FOR_REVIEW = "QUEUED_FOR_REVIEW"
    SKIPPED = "SKIPPED"


@dataclasses.dataclass
class KammImportOutcome:
    status: KammImportStatus
    reason: str
    reservation: Reservation | None = None
    queue_item: UnmatchedImportItem | None = None


def process_kamm_booking_email(session: Session, raw_text: str) -> KammImportOutcome:
    parsed = parse_booking_confirmation_email(raw_text)

    if not parsed.reservation_number or not parsed.check_in or not parsed.check_out:
        return KammImportOutcome(
            status=KammImportStatus.SKIPPED,
            reason=(
                "Could not extract required fields "
                f"({', '.join(parsed.missing_fields)}) from this email - skipped, cannot "
                "safely deduplicate or book without a reservation number and both dates."
            ),
        )

    match = match_kamm_apartment(parsed.room_type_label)

    if match.matched:
        apartment = session.execute(
            select(Apartment).where(Apartment.code == match.apartment_code)
        ).scalar_one()

        try:
            reservation, _action = upsert_reservation_from_external(
                session,
                channel=Channel.BOOKING,
                external_reservation_id=parsed.reservation_number,
                apartment_id=apartment.id,
                check_in=parsed.check_in,
                check_out=parsed.check_out,
                notes=parsed.room_type_label,
            )
        except ReservationConflictError:
            queue_item = _queue_for_review(
                session,
                parsed,
                reason=(
                    f"Matched apartment {match.apartment_code!r} but it already has a "
                    "conflicting active reservation for these dates - needs manual review."
                ),
            )
            return KammImportOutcome(
                status=KammImportStatus.QUEUED_FOR_REVIEW,
                reason=queue_item.reason or "",
                queue_item=queue_item,
            )

        return KammImportOutcome(
            status=KammImportStatus.IMPORTED,
            reason=match.reason,
            reservation=reservation,
        )

    queue_item = _queue_for_review(session, parsed, reason=match.reason)

    return KammImportOutcome(
        status=KammImportStatus.QUEUED_FOR_REVIEW,
        reason=match.reason,
        queue_item=queue_item,
    )


def _queue_for_review(
    session: Session, parsed: ParsedBookingEmail, *, reason: str
) -> UnmatchedImportItem:
    existing = session.execute(
        select(UnmatchedImportItem).where(
            UnmatchedImportItem.channel == Channel.BOOKING,
            UnmatchedImportItem.external_reservation_id == parsed.reservation_number,
        )
    ).scalar_one_or_none()

    if existing is not None:
        existing.check_in = parsed.check_in
        existing.check_out = parsed.check_out
        existing.guest_name = parsed.guest_name
        existing.room_type_label = parsed.room_type_label
        existing.raw_source_text = parsed.raw_text
        existing.reason = reason
        session.flush()
        return existing

    item = UnmatchedImportItem(
        channel=Channel.BOOKING,
        external_reservation_id=parsed.reservation_number,
        check_in=parsed.check_in,
        check_out=parsed.check_out,
        guest_name=parsed.guest_name,
        room_type_label=parsed.room_type_label,
        raw_source_text=parsed.raw_text,
        reason=reason,
        status=ImportItemStatus.PENDING,
    )
    session.add(item)
    session.flush()

    return item


def resolve_unmatched_import_item(
    session: Session,
    item: UnmatchedImportItem,
    apartment_id: str,
) -> Reservation:
    """Operator picks the correct apartment for a queued item. Never automatic."""
    reservation, _action = upsert_reservation_from_external(
        session,
        channel=item.channel,
        external_reservation_id=item.external_reservation_id,
        apartment_id=apartment_id,
        check_in=item.check_in,
        check_out=item.check_out,
        notes=item.room_type_label,
    )

    item.status = ImportItemStatus.RESOLVED
    item.resolved_apartment_id = apartment_id
    item.resolved_reservation_id = reservation.id

    session.flush()

    return reservation
