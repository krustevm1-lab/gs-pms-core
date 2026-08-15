"""Orchestrates KAMM Booking notification handling: parse -> flag -> (later) resolve.

Confirmed against a real email: Booking's "new reservation" notification for
this property carries only a reservation number and a hotel id - no guest
name, no check-out date, no room. So this can never auto-create a complete
reservation; the honest job here is to record that a reservation exists and
surface it for an operator to complete after checking the extranet link.

KNOWN_KAMM_HOTEL_ID guards against filing a non-KAMM Booking notification
into this queue by mistake, in case this ever runs across all Booking mail
rather than a pre-filtered KAMM-only inbox/label.
"""

from __future__ import annotations

import dataclasses
import enum

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.availability import upsert_reservation_from_external
from gs_pms.domain.enums import Channel, ImportItemStatus
from gs_pms.domain.models import Reservation, UnmatchedImportItem
from gs_pms.guests import get_or_create_guest
from gs_pms.importers.booking_notification import (
    BookingNotification,
    parse_booking_notification_email,
)

KNOWN_KAMM_HOTEL_ID = "13885890"


class KammImportStatus(str, enum.Enum):
    QUEUED_FOR_REVIEW = "QUEUED_FOR_REVIEW"
    SKIPPED = "SKIPPED"


@dataclasses.dataclass
class KammImportOutcome:
    status: KammImportStatus
    reason: str
    queue_item: UnmatchedImportItem | None = None


def process_kamm_booking_notification(session: Session, raw_text: str) -> KammImportOutcome:
    notification = parse_booking_notification_email(raw_text)

    if not notification.reservation_number:
        return KammImportOutcome(
            status=KammImportStatus.SKIPPED,
            reason="Could not find a reservation number in this email - skipped.",
        )

    if notification.hotel_id and notification.hotel_id != KNOWN_KAMM_HOTEL_ID:
        return KammImportOutcome(
            status=KammImportStatus.SKIPPED,
            reason=(
                f"hotel_id {notification.hotel_id!r} does not match the known KAMM property "
                f"({KNOWN_KAMM_HOTEL_ID!r}) - not a KAMM reservation, skipped."
            ),
        )

    queue_item = _record_notification(session, notification)

    return KammImportOutcome(
        status=KammImportStatus.QUEUED_FOR_REVIEW,
        reason=queue_item.reason or "",
        queue_item=queue_item,
    )


def _record_notification(
    session: Session, notification: BookingNotification
) -> UnmatchedImportItem:
    reason = (
        "Booking's notification email has no guest name, check-out date, or room - "
        "open the extranet link, read the real details, then resolve this item with "
        "the correct apartment and dates."
    )

    existing = session.execute(
        select(UnmatchedImportItem).where(
            UnmatchedImportItem.channel == Channel.BOOKING,
            UnmatchedImportItem.external_reservation_id == notification.reservation_number,
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.status == ImportItemStatus.PENDING:
            existing.check_in = existing.check_in or notification.notification_date
            existing.extranet_url = notification.extranet_url or existing.extranet_url
            existing.raw_source_text = notification.raw_text
            existing.reason = reason
            session.flush()
        return existing

    item = UnmatchedImportItem(
        channel=Channel.BOOKING,
        external_reservation_id=notification.reservation_number,
        check_in=notification.notification_date,
        check_out=None,
        extranet_url=notification.extranet_url,
        raw_source_text=notification.raw_text,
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
    *,
    check_in=None,
    check_out=None,
    guest_name: str | None = None,
) -> Reservation:
    """Operator completes a queued item with the real details from the extranet.

    check_in/check_out fall back to whatever the item already has (e.g. a
    confirmed iCal-derived date), but must be supplied here whenever the
    source - like a bare Booking notification email - never had them.
    """
    resolved_check_in = check_in or item.check_in
    resolved_check_out = check_out or item.check_out

    if resolved_check_in is None or resolved_check_out is None:
        raise ValueError(
            "check_in and check_out are required to resolve this item - the source did not "
            "provide them, so they must be supplied explicitly."
        )

    resolved_guest_name = guest_name or item.guest_name
    guest_id = get_or_create_guest(session, resolved_guest_name).id if resolved_guest_name else None

    reservation, _action = upsert_reservation_from_external(
        session,
        channel=item.channel,
        external_reservation_id=item.external_reservation_id,
        apartment_id=apartment_id,
        check_in=resolved_check_in,
        check_out=resolved_check_out,
        notes=item.room_type_label,
        guest_id=guest_id,
        price=item.price,
        commission=item.commission,
        currency=item.currency,
    )

    item.status = ImportItemStatus.RESOLVED
    item.resolved_apartment_id = apartment_id
    item.resolved_reservation_id = reservation.id

    session.flush()

    return reservation
