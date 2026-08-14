"""Parser for Booking.com's actual "new reservation" notification email.

Confirmed against a real email (2026-08-14): Booking's notification for this
property carries ONLY a reservation number, a hotel id (embedded in the
admin.booking.com link), and a single date in the subject line - no guest
name, no check-out date, no room/unit label. There is no richer follow-up
email; this is genuinely everything email gives us.

That means email alone can never produce a complete, bookable reservation
for KAMM (whose apartments have no per-unit iCal - see kamm_matching.py).
The realistic job of this module is to raise a flag: "a reservation exists,
here is its number and a link to the extranet" - an operator opens the link,
reads the real guest/dates/room, and completes the reservation manually via
kamm_import.resolve_unmatched_import_item.

The single subject-line date is DELIBERATELY not treated as a confirmed
check-in: we don't know if it is check-in, booking date, or something else
without cross-referencing the extranet, so it is surfaced only as a hint.
"""

from __future__ import annotations

import dataclasses
import datetime
import re

_BULGARIAN_MONTHS = {
    "януари": 1,
    "февруари": 2,
    "март": 3,
    "април": 4,
    "май": 5,
    "юни": 6,
    "юли": 7,
    "август": 8,
    "септември": 9,
    "октомври": 10,
    "ноември": 11,
    "декември": 12,
}

_RES_ID_FROM_URL_PATTERN = re.compile(r"res_id=(\d+)")
_HOTEL_ID_FROM_URL_PATTERN = re.compile(r"hotel_id=(\d+)")
_EXTRANET_URL_PATTERN = re.compile(r"https://admin\.booking\.com/\S+")

_RESERVATION_LABEL_PATTERN = re.compile(
    r"(?:Booking confirmation|Reservation number|Booking number)\s*[—\-:]\s*(\d{6,})",
    re.IGNORECASE,
)

_BULGARIAN_DATE_PATTERN = re.compile(
    r"(\d{1,2})\s+([А-Яа-яЁё]+)\s+(\d{4})\s*г\.?"
)


@dataclasses.dataclass
class BookingNotification:
    reservation_number: str | None
    hotel_id: str | None
    notification_date: datetime.date | None
    extranet_url: str | None
    raw_text: str
    missing_fields: list[str]


def parse_booking_notification_email(text: str) -> BookingNotification:
    reservation_number = _first_match(_RES_ID_FROM_URL_PATTERN, text) or _first_match(
        _RESERVATION_LABEL_PATTERN, text
    )
    hotel_id = _first_match(_HOTEL_ID_FROM_URL_PATTERN, text)
    extranet_url = _first_match(_EXTRANET_URL_PATTERN, text, whole_match=True)
    notification_date = _parse_bulgarian_date(text)

    missing_fields = []
    if not reservation_number:
        missing_fields.append("reservation_number")
    if not hotel_id:
        missing_fields.append("hotel_id")

    return BookingNotification(
        reservation_number=reservation_number,
        hotel_id=hotel_id,
        notification_date=notification_date,
        extranet_url=extranet_url,
        raw_text=text,
        missing_fields=missing_fields,
    )


def _first_match(pattern: re.Pattern[str], text: str, *, whole_match: bool = False) -> str | None:
    match = pattern.search(text)

    if not match:
        return None

    value = match.group(0) if whole_match else match.group(1)

    return value.strip() or None


def _parse_bulgarian_date(text: str) -> datetime.date | None:
    match = _BULGARIAN_DATE_PATTERN.search(text)

    if not match:
        return None

    day_text, month_text, year_text = match.groups()
    month = _BULGARIAN_MONTHS.get(month_text.lower())

    if month is None:
        return None

    try:
        return datetime.date(int(year_text), month, int(day_text))
    except ValueError:
        return None
