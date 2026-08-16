import datetime

from sqlalchemy import select

from gs_pms.availability import create_reservation
from gs_pms.dashboard import build_dashboard_summary
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment
from gs_pms.importers.kamm_import import process_kamm_booking_notification

TODAY = datetime.date(2026, 9, 15)

REAL_KAMM_EMAIL = """
Booking confirmation - 6381039207
https://admin.booking.com/hotel/hoteladmin/extranet_ng/manage/booking.html?res_id=6381039207&hotel_id=13885890
"""


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_arrivals_departures_and_in_house(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    c22 = _apartment(seeded_session, "C22")
    c26 = _apartment(seeded_session, "C26")

    # Checks in today.
    create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=TODAY,
        check_out=TODAY + datetime.timedelta(days=3),
    )
    # Checks out today - should NOT also count as in-house (checkout day is free).
    create_reservation(
        seeded_session,
        apartment_id=c22.id,
        channel=Channel.DIRECT,
        check_in=TODAY - datetime.timedelta(days=3),
        check_out=TODAY,
    )
    # Already in house, spanning today.
    create_reservation(
        seeded_session,
        apartment_id=c26.id,
        channel=Channel.DIRECT,
        check_in=TODAY - datetime.timedelta(days=1),
        check_out=TODAY + datetime.timedelta(days=2),
    )

    summary = build_dashboard_summary(seeded_session, today=TODAY)

    assert [r.apartment.code for r in summary.arrivals_today] == ["A5"]
    assert [r.apartment.code for r in summary.departures_today] == ["C22"]
    assert [r.apartment.code for r in summary.in_house] == ["A5", "C26"]
    assert summary.active_reservation_count == 3


def test_upcoming_arrivals_within_window_excludes_today_and_far_future(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    g2 = _apartment(seeded_session, "G2")
    g6 = _apartment(seeded_session, "G6")

    create_reservation(  # today - not "upcoming"
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=TODAY,
        check_out=TODAY + datetime.timedelta(days=2),
    )
    create_reservation(  # in 3 days - upcoming
        seeded_session,
        apartment_id=g2.id,
        channel=Channel.DIRECT,
        check_in=TODAY + datetime.timedelta(days=3),
        check_out=TODAY + datetime.timedelta(days=5),
    )
    create_reservation(  # in 30 days - too far
        seeded_session,
        apartment_id=g6.id,
        channel=Channel.DIRECT,
        check_in=TODAY + datetime.timedelta(days=30),
        check_out=TODAY + datetime.timedelta(days=32),
    )

    summary = build_dashboard_summary(seeded_session, today=TODAY)

    assert [r.apartment.code for r in summary.upcoming_arrivals] == ["G2"]


def test_pending_kamm_review_count(seeded_session):
    process_kamm_booking_notification(seeded_session, REAL_KAMM_EMAIL)

    summary = build_dashboard_summary(seeded_session, today=TODAY)

    assert summary.pending_kamm_review_count == 1


def test_channel_mix_counts_active_reservations_per_channel(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    c22 = _apartment(seeded_session, "C22")
    c26 = _apartment(seeded_session, "C26")

    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=TODAY, check_out=TODAY + datetime.timedelta(days=2),
    )
    create_reservation(
        seeded_session, apartment_id=c22.id, channel=Channel.BOOKING,
        check_in=TODAY, check_out=TODAY + datetime.timedelta(days=2),
    )
    create_reservation(
        seeded_session, apartment_id=c26.id, channel=Channel.BOOKING,
        check_in=TODAY, check_out=TODAY + datetime.timedelta(days=2),
    )

    summary = build_dashboard_summary(seeded_session, today=TODAY)

    assert summary.channel_mix == {Channel.DIRECT: 1, Channel.BOOKING: 2, Channel.AIRBNB: 0}


def test_cancelled_reservations_are_excluded_everywhere(seeded_session):
    from gs_pms.availability import cancel_reservation

    a5 = _apartment(seeded_session, "A5")
    reservation = create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=TODAY,
        check_out=TODAY + datetime.timedelta(days=2),
    )
    cancel_reservation(seeded_session, reservation)

    summary = build_dashboard_summary(seeded_session, today=TODAY)

    assert summary.arrivals_today == []
    assert summary.in_house == []
    assert summary.active_reservation_count == 0
