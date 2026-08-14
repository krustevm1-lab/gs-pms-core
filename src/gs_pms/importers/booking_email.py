"""Deterministic parser for Booking.com confirmation emails.

This exists for KAMM apartments (76, 77, 78, 92, 28, 29), which share one
Booking property ID (13885890) with no per-apartment iCal feed - see project
notes gs-pms-kamm-booking. Email text is the only signal available for which
room type was booked, so this module only extracts structured fields; it
never guesses which physical apartment those fields correspond to (that is
kamm_matching.py's job, and it is deliberately conservative).

NOTE: field patterns below are a best effort based on Booking's typical
confirmation-email structure and have not yet been validated against a real
forwarded email from this property. Treat as a first draft to check against
an actual sample before relying on it for production import.
"""

from __future__ import annotations

import dataclasses
import datetime
import re

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%a, %b %d, %Y",
    "%d.%m.%Y",
)

_RESERVATION_NUMBER_PATTERN = re.compile(
    r"(?:Reservation|Booking)\s*(?:number|#|no\.?)\s*[:\-]?\s*(\d{6,})",
    re.IGNORECASE,
)

_GUEST_NAME_PATTERN = re.compile(
    r"Guest(?:\s*name)?\s*[:\-]\s*(.+)",
    re.IGNORECASE,
)

_CHECK_IN_PATTERN = re.compile(
    r"Check-?in(?:\s*date)?\s*[:\-]\s*([^\n\r]+)",
    re.IGNORECASE,
)

_CHECK_OUT_PATTERN = re.compile(
    r"Check-?out(?:\s*date)?\s*[:\-]\s*([^\n\r]+)",
    re.IGNORECASE,
)

_ROOM_TYPE_PATTERN = re.compile(
    r"(?:Room type|Unit|Room|Accommodation)\s*[:\-]\s*([^\n\r]+)",
    re.IGNORECASE,
)


@dataclasses.dataclass
class ParsedBookingEmail:
    reservation_number: str | None
    guest_name: str | None
    check_in: datetime.date | None
    check_out: datetime.date | None
    room_type_label: str | None
    missing_fields: list[str]
    raw_text: str

    @property
    def is_complete(self) -> bool:
        return not self.missing_fields


def parse_booking_confirmation_email(text: str) -> ParsedBookingEmail:
    reservation_number = _first_match(_RESERVATION_NUMBER_PATTERN, text)
    guest_name = _first_match(_GUEST_NAME_PATTERN, text)
    room_type_label = _first_match(_ROOM_TYPE_PATTERN, text)

    check_in = _parse_date(_first_match(_CHECK_IN_PATTERN, text))
    check_out = _parse_date(_first_match(_CHECK_OUT_PATTERN, text))

    missing_fields = []

    if not reservation_number:
        missing_fields.append("reservation_number")
    if not check_in:
        missing_fields.append("check_in")
    if not check_out:
        missing_fields.append("check_out")
    if not room_type_label:
        missing_fields.append("room_type_label")

    return ParsedBookingEmail(
        reservation_number=reservation_number,
        guest_name=guest_name,
        check_in=check_in,
        check_out=check_out,
        room_type_label=room_type_label,
        missing_fields=missing_fields,
        raw_text=text,
    )


def _first_match(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)

    if not match:
        return None

    return match.group(1).strip() or None


def _parse_date(raw: str | None) -> datetime.date | None:
    if not raw:
        return None

    cleaned = raw.strip()

    for fmt in _DATE_FORMATS:
        try:
            return datetime.datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue

    return None
