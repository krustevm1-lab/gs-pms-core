"""Beds24 channel-manager adapter - the only implementation of
channel_manager.base today (see that module's docstring for why the split
exists). Handles exchanging the refresh token for a short-lived access
token, normalizing a booking webhook payload into the same shape iCal/Gmail
already produce, and pushing availability changes back out.

Field values (the channel/status enums, unitId presence for a qty=1 room)
are taken from Beds24's published OpenAPI spec
(https://api.beds24.com/v2/apiV2.yaml) as of 2026-08-24 - confirm against a
real test booking once the pilot property (G14) has one, since a spec and a
live payload aren't always identical.
"""

from __future__ import annotations

import datetime
import decimal
import os
import time

import requests
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.channel_manager.base import NormalizedBookingEvent, UnmappedBookingEvent
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment, Beds24RoomMapping

BASE_URL = "https://beds24.com/api/v2"

# Beds24's own channel value -> ours. "direct" isn't in Beds24's published
# OpenAPI enum (confirmed 2026-08-24 against a real test booking added
# straight in Beds24's control panel - the live API and the spec don't
# perfectly agree, exactly the risk flagged in this module's docstring).
# Anything else (agoda, expedia, vrbo, ...) isn't wired up and is
# deliberately left unmapped so it routes to manual review instead of being
# silently misfiled as one of these.
_CHANNEL_MAP = {
    "booking": Channel.BOOKING,
    "airbnb": Channel.AIRBNB,
    "direct": Channel.DIRECT,
}

_CANCELLED_STATUSES = {"cancelled"}

# KAMM's three GoldenSands Apartments (property 350269) room types, fixed and
# hardcoded like KAMM_CODES on the frontend - Beds24's own "units" for these
# aren't named/tied to a physical apartment (confirmed empty "Unit Names" in
# Beds24's Rooms > Setup), so this is only enough to narrow "which apartment"
# down to the right subset for a human to pick from, never to auto-resolve.
_KAMM_ROOM_LABELS = {
    722630: "One-Bedroom Apartment",
    722631: "Love Apartment",
    722632: "Presidential Top Floor Apartment",
}


class Beds24AuthError(Exception):
    pass


class Beds24ApiError(Exception):
    pass


class Beds24Client:
    """One instance per process is enough - the access token is cached in
    memory and refreshed on demand, same lifetime as the app itself."""

    def __init__(self, refresh_token: str | None = None):
        self.refresh_token = refresh_token or os.environ.get("BEDS24_REFRESH_TOKEN")
        if not self.refresh_token:
            raise Beds24AuthError("BEDS24_REFRESH_TOKEN is not set.")
        self._access_token: str | None = None
        self._access_token_expires_at: float = 0.0

    def _ensure_access_token(self) -> str:
        # 60s safety margin so a call doesn't start with a token that
        # expires mid-request.
        if self._access_token and time.time() < self._access_token_expires_at - 60:
            return self._access_token

        response = requests.get(
            f"{BASE_URL}/authentication/token",
            headers={"accept": "application/json", "refreshToken": self.refresh_token},
            timeout=15,
        )
        if response.status_code != 200:
            raise Beds24AuthError(f"Could not refresh Beds24 access token: {response.text}")

        data = response.json()
        self._access_token = data["token"]
        self._access_token_expires_at = time.time() + data["expiresIn"]
        return self._access_token

    def _headers(self) -> dict[str, str]:
        return {"accept": "application/json", "token": self._ensure_access_token()}

    def push_availability(
        self, room_id: int, from_date: datetime.date, to_date: datetime.date, *, available: bool
    ) -> None:
        """Closes or reopens a date range for a room. Uses `override`
        (blackout/none) rather than hand-computing numAvail - it's the
        semantically explicit form and behaves correctly regardless of the
        room's qty, matching how Booking.com's own "CLOSED - Not available"
        closures already work in this app (see importers/ical.py)."""
        payload = [
            {
                "roomId": room_id,
                "calendar": [
                    {
                        "from": from_date.isoformat(),
                        "to": to_date.isoformat(),
                        "override": "none" if available else "blackout",
                    }
                ],
            }
        ]
        response = requests.post(
            f"{BASE_URL}/inventory/rooms/calendar",
            headers={**self._headers(), "Content-Type": "application/json"},
            json=payload,
            timeout=15,
        )
        if response.status_code >= 400:
            raise Beds24ApiError(
                f"Beds24 availability push failed for room {room_id}: "
                f"{response.status_code} {response.text}"
            )

    def get_bookings(self, property_id: int) -> list[dict]:
        """Pulls a property's current bookings directly - used for the
        one-time backfill when a property is newly connected (bookings
        imported straight into Beds24 via its own Booking.com import wizard
        never went through our webhook, so they'd otherwise never appear).
        Returns raw booking dicts in the same shape as the webhook's
        "booking" object, one per item, not yet wrapped for
        parse_booking_webhook - the caller wraps each as {"booking": item}.
        """
        response = requests.get(
            f"{BASE_URL}/bookings",
            headers=self._headers(),
            params={"propertyId": property_id, "includeGuests": "true"},
            timeout=30,
        )
        if response.status_code >= 400:
            raise Beds24ApiError(
                f"Beds24 get_bookings failed for property {property_id}: "
                f"{response.status_code} {response.text}"
            )
        return response.json().get("data", [])


def _find_apartment_id(
    session: Session, property_id: int, room_id: int, unit_id: int | None
) -> str | None:
    """Exact match first; if a unit_id was given but nothing matches, also
    try the single-unit mapping (unit_id NULL) - Beds24 may report unitId=1
    for a qty=1 room even though our own mapping for that case is stored
    without one. Needs confirming against a real payload."""
    stmt = select(Beds24RoomMapping).where(
        Beds24RoomMapping.beds24_property_id == property_id,
        Beds24RoomMapping.beds24_room_id == room_id,
        Beds24RoomMapping.beds24_unit_id == unit_id,
        Beds24RoomMapping.active.is_(True),
    )
    mapping = session.execute(stmt).scalar_one_or_none()

    if mapping is None and unit_id is not None:
        stmt = select(Beds24RoomMapping).where(
            Beds24RoomMapping.beds24_property_id == property_id,
            Beds24RoomMapping.beds24_room_id == room_id,
            Beds24RoomMapping.beds24_unit_id.is_(None),
            Beds24RoomMapping.active.is_(True),
        )
        mapping = session.execute(stmt).scalar_one_or_none()

    return mapping.apartment_id if mapping else None


def parse_booking_webhook(
    session: Session, payload: dict
) -> NormalizedBookingEvent | UnmappedBookingEvent:
    booking = payload.get("booking") or {}
    booking_id = booking.get("id")
    provider_booking_id = str(booking_id) if booking_id is not None else None

    channel_raw = (booking.get("channel") or "").lower()
    channel = _CHANNEL_MAP.get(channel_raw)
    if channel is None:
        return UnmappedBookingEvent(
            provider="beds24",
            provider_booking_id=provider_booking_id,
            reason=f"Unrecognized or unsupported channel '{channel_raw}' - needs manual review.",
            raw_payload=payload,
        )

    property_id = booking.get("propertyId")
    room_id = booking.get("roomId")
    unit_id = booking.get("unitId")

    guest_name = (
        " ".join(part for part in [booking.get("firstName"), booking.get("lastName")] if part).strip()
        or None
    )
    price = booking.get("price")
    commission = booking.get("commission")
    arrival = booking.get("arrival")
    departure = booking.get("departure")

    apartment_id = (
        _find_apartment_id(session, property_id, room_id, unit_id)
        if property_id is not None and room_id is not None
        else None
    )
    if apartment_id is None:
        return UnmappedBookingEvent(
            provider="beds24",
            provider_booking_id=provider_booking_id,
            reason=(
                f"No Beds24RoomMapping for property={property_id} room={room_id} "
                f"unit={unit_id} - assign it to an apartment to create it."
            ),
            raw_payload=payload,
            channel=channel,
            check_in=datetime.date.fromisoformat(arrival) if arrival else None,
            check_out=datetime.date.fromisoformat(departure) if departure else None,
            guest_name=guest_name,
            price=decimal.Decimal(str(price)) if price is not None else None,
            commission=decimal.Decimal(str(commission)) if commission is not None else None,
            room_type_label=_KAMM_ROOM_LABELS.get(room_id),
        )

    if not arrival or not departure:
        return UnmappedBookingEvent(
            provider="beds24",
            provider_booking_id=provider_booking_id,
            reason="Missing arrival/departure date - needs manual review.",
            raw_payload=payload,
            channel=channel,
            guest_name=guest_name,
            price=decimal.Decimal(str(price)) if price is not None else None,
            commission=decimal.Decimal(str(commission)) if commission is not None else None,
        )

    apartment = session.get(Apartment, apartment_id)

    return NormalizedBookingEvent(
        apartment_id=apartment_id,
        channel=channel,
        external_reservation_id=f"beds24-{provider_booking_id}",
        check_in=datetime.date.fromisoformat(arrival),
        check_out=datetime.date.fromisoformat(departure),
        guest_name=guest_name,
        price=decimal.Decimal(str(price)) if price is not None else None,
        commission=decimal.Decimal(str(commission)) if commission is not None else None,
        currency=apartment.currency if apartment else None,
        cancelled=booking.get("status") in _CANCELLED_STATUSES,
    )
