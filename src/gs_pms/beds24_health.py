"""Detects a Beds24 property that's silently missing bookings our own
system never received - the exact failure mode found 2026-08-27/28: 7065's
webhook was never registered, so a real Booking.com reservation sat in
Beds24 for a day with nothing on our side ever knowing about it, only
noticed by chance.

This doesn't replace the webhook - it's the safety net for when a webhook
was never configured, stopped firing, or a booking arrived before it was
ever wired up. Pulls the property's current bookings straight from Beds24
(the same call the one-time backfill endpoint uses) and checks each one
against both the reservations table and the review queue; anything in
neither is a genuine gap.
"""

from __future__ import annotations

import dataclasses
import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.channel_manager.beds24 import Beds24ApiError, Beds24AuthError, Beds24Client
from gs_pms.domain.enums import ReservationStatus
from gs_pms.domain.models import Beds24RoomMapping, Reservation, UnmatchedImportItem

_CANCELLED_STATUSES = {"cancelled"}


def _parse_date(value: str | None) -> datetime.date | None:
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


@dataclasses.dataclass
class Beds24HealthResult:
    bookings_checked: int
    missing: list[str]


def check_beds24_property_health(session: Session, mapping: Beds24RoomMapping) -> Beds24HealthResult:
    client = Beds24Client()
    bookings = client.get_bookings(mapping.beds24_property_id)

    missing: list[str] = []
    for booking in bookings:
        if booking.get("status") in _CANCELLED_STATUSES:
            continue

        booking_id = booking.get("id")
        if booking_id is None:
            continue

        external_id = f"beds24-{booking_id}"

        has_reservation = session.execute(
            select(Reservation.id).where(Reservation.external_reservation_id == external_id)
        ).scalar_one_or_none()
        if has_reservation is not None:
            continue

        # A booking already recorded via a different source first (e.g. the
        # iCal feed created it, Beds24 only confirmed/enriched it later -
        # see apply_beds24_event's _find_exact_match) keeps that source's
        # own external_reservation_id, never ours, so an ID-only check
        # would wrongly flag it as missing. Same apartment + same exact
        # dates is the same "this is the same real stay" rule the rest of
        # this pipeline already uses.
        arrival = _parse_date(booking.get("arrival"))
        departure = _parse_date(booking.get("departure"))
        if arrival is not None and departure is not None:
            has_same_stay = session.execute(
                select(Reservation.id).where(
                    Reservation.apartment_id == mapping.apartment_id,
                    Reservation.status == ReservationStatus.ACTIVE,
                    Reservation.check_in == arrival,
                    Reservation.check_out == departure,
                )
            ).scalar_one_or_none()
            if has_same_stay is not None:
                continue

        # Booking channel isn't tracked on UnmatchedImportItem the same way
        # (external_reservation_id alone is unique per Beds24 booking id
        # regardless of channel, since only Beds24 ever mints "beds24-..."
        # ids), so no channel filter needed here.
        has_queue_item = session.execute(
            select(UnmatchedImportItem.id).where(UnmatchedImportItem.external_reservation_id == external_id)
        ).scalar_one_or_none()
        if has_queue_item is not None:
            continue

        name = " ".join(part for part in [booking.get("firstName"), booking.get("lastName")] if part).strip()
        missing.append(
            f"{external_id} ({name or 'no guest name'}, {booking.get('arrival')} -> {booking.get('departure')})"
        )

    return Beds24HealthResult(bookings_checked=len(bookings), missing=missing)


__all__ = ["Beds24HealthResult", "check_beds24_property_health", "Beds24ApiError", "Beds24AuthError"]
