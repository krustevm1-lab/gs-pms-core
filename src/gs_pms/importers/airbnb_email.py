"""Parser for Airbnb's "Reservation confirmed" guest email.

Confirmed against a real email (2026-08-15): unlike Booking's bare KAMM
notification, Airbnb's confirmation email is genuinely rich - guest name,
exact check-in/check-out, price breakdown, and host payout are all present
in a predictable layout. That richness is the whole point of this module:
see gs_pms.importers.airbnb_email_import for how it's used to *enrich* an
existing Booking-sourced reservation rather than book anything on its own
(see that module's docstring for the "Booking is primary" design decision).

The guest's full name is read from the email SUBJECT
("Reservation confirmed - {Full Name} arrives {Date}"), not the body - the
body only reliably gives a first name ("welcome Mario."), and elsewhere
repeats the name next to a URL in a way that isn't robustly distinguishable
from surrounding text.

Dates in the body are usually bare ("Sat, Aug 15"), but for stays far enough
out Airbnb includes an explicit year ("Wed, Apr 28, 2027") - confirmed
against two real emails for bookings roughly 8-9 months out. When present,
that year is used as-is. Otherwise callers must pass `received_at` (the
email's server-assigned receive time) for year inference: since a
confirmation email is always sent before the stay, any date that would fall
before received_at is assumed to be in the following year. This is computed
independently for check_in and check_out so a stay spanning a New Year's Eve
(check-in Dec, check-out Jan) resolves correctly.
"""

from __future__ import annotations

import dataclasses
import datetime
import re

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_DAY_OF_WEEK = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"

_CHECKIN_CHECKOUT_PATTERN = re.compile(
    rf"{_DAY_OF_WEEK},\s+(\w{{3}})\s+(\d{{1,2}})(?:,\s*(\d{{4}}))?"
    rf"\s{{2,}}{_DAY_OF_WEEK},\s+(\w{{3}})\s+(\d{{1,2}})(?:,\s*(\d{{4}}))?"
)

_CONFIRMATION_CODE_PATTERN = re.compile(r"CONFIRMATION CODE\s*[\r\n]+\s*(\S+)")

_SUBJECT_GUEST_PATTERN = re.compile(r"Reservation confirmed\s*-\s*(.+?)\s+arrives\b", re.IGNORECASE)

_TOTAL_PATTERN = re.compile(r"TOTAL \((\w+)\)\s+[^\d]*([\d,]+\.\d{2})")

_HOST_SERVICE_FEE_PATTERN = re.compile(r"Host service fee\s*\([\d.]+%\)\s+-[^\d]*([\d,]+\.\d{2})")


@dataclasses.dataclass
class ParsedAirbnbConfirmation:
    confirmation_code: str | None
    guest_name: str | None
    check_in: datetime.date | None
    check_out: datetime.date | None
    total_price: str | None
    commission: str | None
    currency: str | None
    raw_text: str
    missing_fields: list[str]


def parse_airbnb_confirmation_email(
    subject: str, body: str, received_at: datetime.datetime
) -> ParsedAirbnbConfirmation:
    confirmation_code = _first_match(_CONFIRMATION_CODE_PATTERN, body)
    guest_name = _first_match(_SUBJECT_GUEST_PATTERN, subject)
    check_in, check_out = _parse_stay_dates(body, received_at)

    total_match = _TOTAL_PATTERN.search(body)
    currency = total_match.group(1) if total_match else None
    total_price = total_match.group(2).replace(",", "") if total_match else None

    commission_match = _HOST_SERVICE_FEE_PATTERN.search(body)
    commission = commission_match.group(1).replace(",", "") if commission_match else None

    missing_fields = []
    if not confirmation_code:
        missing_fields.append("confirmation_code")
    if not guest_name:
        missing_fields.append("guest_name")
    if not check_in:
        missing_fields.append("check_in")
    if not check_out:
        missing_fields.append("check_out")
    if not total_price:
        missing_fields.append("total_price")

    return ParsedAirbnbConfirmation(
        confirmation_code=confirmation_code,
        guest_name=guest_name,
        check_in=check_in,
        check_out=check_out,
        total_price=total_price,
        commission=commission,
        currency=currency,
        raw_text=body,
        missing_fields=missing_fields,
    )


def _first_match(pattern: re.Pattern[str], text: str) -> str | None:
    match = pattern.search(text)

    if not match:
        return None

    value = match.group(1).strip()

    return value or None


def _parse_stay_dates(
    body: str, received_at: datetime.datetime
) -> tuple[datetime.date | None, datetime.date | None]:
    match = _CHECKIN_CHECKOUT_PATTERN.search(body)

    if not match:
        return None, None

    in_month_text, in_day_text, in_year_text, out_month_text, out_day_text, out_year_text = (
        match.groups()
    )

    check_in = _infer_date(in_month_text, in_day_text, in_year_text, received_at)
    check_out = _infer_date(out_month_text, out_day_text, out_year_text, received_at)

    return check_in, check_out


def _infer_date(
    month_text: str, day_text: str, year_text: str | None, received_at: datetime.datetime
) -> datetime.date | None:
    month = _MONTHS.get(month_text.lower()[:3])

    if month is None:
        return None

    if year_text:
        try:
            return datetime.date(int(year_text), month, int(day_text))
        except ValueError:
            return None

    try:
        year = received_at.year
        candidate = datetime.date(year, month, int(day_text))
    except ValueError:
        return None

    # A confirmation email is always sent before the stay - a candidate date
    # that falls before the email arrived must actually be next year.
    if candidate < received_at.date():
        candidate = datetime.date(year + 1, month, int(day_text))

    return candidate
