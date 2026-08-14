import datetime

from gs_pms.importers.booking_notification import parse_booking_notification_email

# Real KAMM "new reservation" notification email (guest-identifying details
# were never present in the original - Booking's template doesn't include
# them). hotel_id=13885890 is the confirmed KAMM shared Booking property.
REAL_KAMM_EMAIL = """
Booking.com - Нова резервация! (6381039207, петък, 14 август 2026 г.)

От съображения за сигурност се уверете, че вашето URL изглежда така https://admin.booking.com, когато влизате в системата.

Booking confirmation — 6381039207
IATA/TIDS: PC029090
Вие току-що получихте резервация от Booking.com гост.
Това е резервация от програмата Smart Flex. Няма нужда да правите нищо в момента.

В случай, че линкът не работи, можете да копирате това в браузъра си:
https://admin.booking.com/hotel/hoteladmin/extranet_ng/manage/booking.html?res_id=6381039207&hotel_id=13885890&lang=bg&from_confirmation_email=1

С уважение,
Екипът на Booking.com
"""


def test_extracts_reservation_number_from_extranet_link():
    notification = parse_booking_notification_email(REAL_KAMM_EMAIL)

    assert notification.reservation_number == "6381039207"


def test_extracts_hotel_id_confirming_kamm_property():
    notification = parse_booking_notification_email(REAL_KAMM_EMAIL)

    assert notification.hotel_id == "13885890"


def test_extracts_extranet_url():
    notification = parse_booking_notification_email(REAL_KAMM_EMAIL)

    assert notification.extranet_url is not None
    assert notification.extranet_url.startswith("https://admin.booking.com/")


def test_parses_bulgarian_subject_date_as_a_hint():
    notification = parse_booking_notification_email(REAL_KAMM_EMAIL)

    assert notification.notification_date == datetime.date(2026, 8, 14)


def test_no_missing_required_fields_for_a_well_formed_notification():
    notification = parse_booking_notification_email(REAL_KAMM_EMAIL)

    assert notification.missing_fields == []


def test_email_without_reservation_number_reports_missing_field():
    notification = parse_booking_notification_email("Some unrelated email with no booking info.")

    assert "reservation_number" in notification.missing_fields
    assert notification.reservation_number is None
