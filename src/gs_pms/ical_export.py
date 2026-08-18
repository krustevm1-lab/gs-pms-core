"""iCal export - the reverse of importers/ical.py: instead of pulling an
external channel's calendar in, this builds a calendar FOR a channel
listing that Booking.com/Airbnb can subscribe to via their own native
"import calendar" feature (the same free mechanism they already use to
sync with each other). A DIRECT reservation created here then blocks those
dates on the external platforms too, closing the loop without a paid
channel manager.

Scoped per ChannelListing, not per apartment: that entity already carries
both the apartment and the channel, so a listing's own feed excludes that
same channel's reservations - no point telling Booking.com about a booking
it already knows about, it only needs to see blocks that originated
elsewhere (a different channel, or a DIRECT booking).

The export URL's token is HMAC-derived from the listing's id and
SESSION_SECRET (the same signing technique api/auth.py already uses for
session cookies) rather than a stored per-row secret - nothing new to
persist or backfill, and it naturally rotates if SESSION_SECRET ever does.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import os

from icalendar import Calendar, Event
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.domain.enums import ReservationStatus
from gs_pms.domain.models import ChannelListing, Reservation

CALENDAR_PRODID = "-//GS Apartments PMS//Calendar Export//EN"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def export_token(channel_listing_id: str) -> str:
    secret = os.environ.get("SESSION_SECRET", "")
    return hmac.new(secret.encode(), channel_listing_id.encode(), hashlib.sha256).hexdigest()


def verify_export_token(channel_listing_id: str, token: str) -> bool:
    return hmac.compare_digest(export_token(channel_listing_id), token)


def build_channel_listing_calendar(session: Session, channel_listing: ChannelListing) -> bytes:
    stmt = select(Reservation).where(
        Reservation.apartment_id == channel_listing.apartment_id,
        Reservation.status == ReservationStatus.ACTIVE,
        Reservation.channel != channel_listing.channel,
    )
    reservations = session.execute(stmt).scalars().all()

    calendar = Calendar()
    calendar.add("prodid", CALENDAR_PRODID)
    calendar.add("version", "2.0")
    calendar.add("calscale", "GREGORIAN")
    calendar.add("x-wr-calname", f"{channel_listing.apartment.code} - GS Apartments")

    now = _utcnow()
    for reservation in reservations:
        event = Event()
        event.add("uid", f"gs-pms-{reservation.id}@gs-apartments")
        event.add("dtstart", reservation.check_in)
        event.add("dtend", reservation.check_out)
        event.add("summary", f"Not available ({reservation.channel.value.title()})")
        event.add("dtstamp", now)
        calendar.add_component(event)

    return calendar.to_ical()
