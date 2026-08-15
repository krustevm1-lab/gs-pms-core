import datetime

from gs_pms.importers.airbnb_email import parse_airbnb_confirmation_email

# Real Airbnb "Reservation confirmed" email, fetched via the Gmail integration
# on 2026-08-15. Line endings and layout match the source exactly (Airbnb's
# HTML-to-text conversion inserts blank lines between two-column labels and
# their values).
REAL_SUBJECT = "Reservation confirmed - Mario Neaca arrives Aug 15"

REAL_BODY = (
    "NEW BOOKING CONFIRMED! MARIO ARRIVES AUG 15.\r\n"
    "\r\n"
    "Send a message to confirm check-in details or welcome Mario.\r\n"
    "\r\n"
    "https://www.airbnb.com/hosting/reservations/details/HM933AZM5C\r\n"
    "\r\n"
    "Identity verified · 3 reviews\r\n"
    "\r\n"
    "LUXURY APARTMENT WITH SEA VIEW\r\n"
    "\r\n"
    "Entire home/apt\r\n"
    "\r\n"
    "Check-in      Checkout\r\n"
    "              \r\n"
    "Sat, Aug 15   Wed, Aug 19\r\n"
    "              \r\n"
    "3:00 PM       11:00 AM\r\n"
    "\r\n"
    "GUESTS\r\n"
    "\r\n"
    "2 adults, 1 infant\r\n"
    "\r\n"
    "CONFIRMATION CODE\r\n"
    "HM933AZM5C\r\n"
    "\r\n"
    "GUEST PAID\r\n"
    "\r\n"
    "€153.00 x 4 nights   €612.00\r\n"
    "\r\n"
    "Guest service fee   €0.00\r\n"
    "\r\n"
    "TOTAL (EUR)   €612.00\r\n"
    "\r\n"
    "HOST PAYOUT\r\n"
    "\r\n"
    "4 nights room fee   €612.00\r\n"
    "\r\n"
    "Host service fee (15.5%)   -€94.86\r\n"
    "\r\n"
    "YOU EARN   €517.14\r\n"
)


def test_parses_real_airbnb_confirmation_email():
    received_at = datetime.datetime(2026, 8, 10, 9, 0, tzinfo=datetime.timezone.utc)

    parsed = parse_airbnb_confirmation_email(REAL_SUBJECT, REAL_BODY, received_at)

    assert parsed.confirmation_code == "HM933AZM5C"
    assert parsed.guest_name == "Mario Neaca"
    assert parsed.check_in == datetime.date(2026, 8, 15)
    assert parsed.check_out == datetime.date(2026, 8, 19)
    assert parsed.total_price == "612.00"
    assert parsed.commission == "94.86"
    assert parsed.currency == "EUR"
    assert parsed.missing_fields == []


def test_infers_next_year_when_stay_is_after_new_year():
    received_at = datetime.datetime(2026, 12, 20, 9, 0, tzinfo=datetime.timezone.utc)
    body = REAL_BODY.replace("Sat, Aug 15   Wed, Aug 19", "Wed, Dec 30   Sun, Jan 3")

    parsed = parse_airbnb_confirmation_email(REAL_SUBJECT, body, received_at)

    assert parsed.check_in == datetime.date(2026, 12, 30)
    assert parsed.check_out == datetime.date(2027, 1, 3)


def test_parses_dates_with_explicit_year_for_far_out_bookings():
    """Confirmed against a real email (2026-08-15): for stays far enough out,
    Airbnb includes an explicit year instead of leaving it to be inferred."""
    received_at = datetime.datetime(2026, 8, 15, 9, 0, tzinfo=datetime.timezone.utc)
    body = REAL_BODY.replace(
        "Sat, Aug 15   Wed, Aug 19", "Wed, Apr 28, 2027   Fri, May 7, 2027"
    )

    parsed = parse_airbnb_confirmation_email(REAL_SUBJECT, body, received_at)

    assert parsed.check_in == datetime.date(2027, 4, 28)
    assert parsed.check_out == datetime.date(2027, 5, 7)


def test_reports_missing_fields_when_email_is_unparseable():
    parsed = parse_airbnb_confirmation_email(
        "Some other subject", "no useful content here", datetime.datetime.now(datetime.timezone.utc)
    )

    assert parsed.confirmation_code is None
    assert "confirmation_code" in parsed.missing_fields
    assert "guest_name" in parsed.missing_fields
    assert "check_in" in parsed.missing_fields
    assert "check_out" in parsed.missing_fields
    assert "total_price" in parsed.missing_fields
