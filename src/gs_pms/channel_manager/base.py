"""Generic channel-manager adapter boundary.

Keeps a provider's own JSON shape (Beds24's booking/webhook payloads, its
property/room/unit id scheme) entirely on that provider's side of this line
- the reservation pipeline (availability.upsert_reservation_from_external)
never needs to know which channel manager produced a NormalizedBookingEvent.
Only one implementation exists today (beds24.py); this exists so a second
provider - or dropping Beds24 for direct OTA API access later - only means
writing one more adapter, not touching the domain model or the reservation
pipeline that already exists for iCal/Gmail.
"""

from __future__ import annotations

import dataclasses
import datetime
import decimal

from gs_pms.domain.enums import Channel


@dataclasses.dataclass
class NormalizedBookingEvent:
    """What every provider adapter must reduce a booking down to before it
    reaches the reservation pipeline - the same shape iCal/Gmail already
    produce, so upsert_reservation_from_external doesn't need to change."""

    apartment_id: str
    channel: Channel
    external_reservation_id: str
    check_in: datetime.date
    check_out: datetime.date
    guest_name: str | None
    price: decimal.Decimal | None
    commission: decimal.Decimal | None
    currency: str | None
    cancelled: bool


@dataclasses.dataclass
class UnmappedBookingEvent:
    """A booking arrived for a property/room/unit with no row in
    Beds24RoomMapping (or a channel string the adapter didn't recognize) -
    routed to manual review rather than guessed, same principle as KAMM's
    unmatched-item queue.
    """

    provider: str
    provider_booking_id: str | None
    reason: str
    raw_payload: dict
    channel: Channel | None = None
    check_in: datetime.date | None = None
    check_out: datetime.date | None = None
    guest_name: str | None = None
    price: decimal.Decimal | None = None
    commission: decimal.Decimal | None = None
    currency: str | None = None
    room_type_label: str | None = None
