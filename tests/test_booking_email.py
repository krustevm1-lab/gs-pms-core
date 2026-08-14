import datetime

from gs_pms.importers.booking_email import parse_booking_confirmation_email

SAMPLE_EMAIL = """
You have a new booking!

Reservation number: 4821093765
Guest name: Ivan Petrov
Check-in: 2026-09-10
Check-out: 2026-09-15
Room type: One Bedroom Apartment

Thank you for using Booking.com.
"""


def test_parses_all_fields_from_a_well_formed_email():
    parsed = parse_booking_confirmation_email(SAMPLE_EMAIL)

    assert parsed.is_complete
    assert parsed.reservation_number == "4821093765"
    assert parsed.guest_name == "Ivan Petrov"
    assert parsed.check_in == datetime.date(2026, 9, 10)
    assert parsed.check_out == datetime.date(2026, 9, 15)
    assert parsed.room_type_label == "One Bedroom Apartment"


def test_alternate_date_format_still_parses():
    email = SAMPLE_EMAIL.replace("2026-09-10", "10 September 2026").replace(
        "2026-09-15", "15 September 2026"
    )

    parsed = parse_booking_confirmation_email(email)

    assert parsed.check_in == datetime.date(2026, 9, 10)
    assert parsed.check_out == datetime.date(2026, 9, 15)


def test_missing_fields_are_reported_not_guessed():
    email = "Reservation number: 123456\nSome unrelated text with no dates."

    parsed = parse_booking_confirmation_email(email)

    assert not parsed.is_complete
    assert "check_in" in parsed.missing_fields
    assert "check_out" in parsed.missing_fields
    assert "room_type_label" in parsed.missing_fields
    assert parsed.check_in is None
    assert parsed.check_out is None
