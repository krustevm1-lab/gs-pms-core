import datetime

from sqlalchemy import select

from gs_pms.domain.enums import Channel, ReservationStatus
from gs_pms.domain.models import Apartment, ChannelListing, Reservation
from gs_pms.importers.ical import parse_ical_feed, sync_ical_feed


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def _listing_for(session, code: str, channel: Channel = Channel.BOOKING) -> ChannelListing:
    apartment = _apartment(session, code)
    listing = ChannelListing(
        apartment_id=apartment.id,
        channel=channel,
        external_listing_id="12345",
        feed_url="https://example.invalid/feed.ics",
    )
    session.add(listing)
    session.flush()
    return listing


def _ics(*events: str) -> str:
    body = "\n".join(events)
    return f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Test//EN\n{body}\nEND:VCALENDAR\n"


def _event(uid: str, check_in: str, check_out: str, summary: str = "Reserved", status: str | None = None) -> str:
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTART;VALUE=DATE:{check_in}",
        f"DTEND;VALUE=DATE:{check_out}",
        f"SUMMARY:{summary}",
    ]
    if status:
        lines.append(f"STATUS:{status}")
    lines.append("END:VEVENT")
    return "\n".join(lines)


def test_parse_basic_reservation_event():
    ics = _ics(_event("evt-1", "20260910", "20260915"))

    events = parse_ical_feed(ics)

    assert len(events) == 1
    assert events[0].uid == "evt-1"
    assert events[0].check_in == datetime.date(2026, 9, 10)
    assert events[0].check_out == datetime.date(2026, 9, 15)
    assert events[0].cancelled is False


def test_sync_creates_reservation_from_feed(seeded_session):
    listing = _listing_for(seeded_session, "C22")
    ics = _ics(_event("evt-1", "20260910", "20260915"))

    result = sync_ical_feed(seeded_session, listing, ics)

    assert result.created == 1
    assert result.events_seen == 1
    assert not result.warnings

    reservation = seeded_session.execute(
        select(Reservation).where(Reservation.external_reservation_id == "evt-1")
    ).scalar_one()
    assert reservation.apartment_id == listing.apartment_id
    assert reservation.status == ReservationStatus.ACTIVE


def test_sync_is_idempotent_on_repeat_run(seeded_session):
    listing = _listing_for(seeded_session, "C22")
    ics = _ics(_event("evt-1", "20260910", "20260915"))

    sync_ical_feed(seeded_session, listing, ics)
    result = sync_ical_feed(seeded_session, listing, ics)

    assert result.created == 0
    assert result.unchanged == 1

    all_reservations = seeded_session.execute(
        select(Reservation).where(Reservation.external_reservation_id == "evt-1")
    ).scalars().all()
    assert len(all_reservations) == 1


def test_sync_detects_removed_event_as_cancellation(seeded_session):
    listing = _listing_for(seeded_session, "C22")

    first_sync = _ics(
        _event("evt-1", "20260910", "20260915"),
        _event("evt-2", "20260920", "20260925"),
    )
    sync_ical_feed(seeded_session, listing, first_sync)

    second_sync = _ics(_event("evt-2", "20260920", "20260925"))
    result = sync_ical_feed(seeded_session, listing, second_sync)

    assert result.cancelled == 1

    evt1 = seeded_session.execute(
        select(Reservation).where(Reservation.external_reservation_id == "evt-1")
    ).scalar_one()
    assert evt1.status == ReservationStatus.CANCELLED

    evt2 = seeded_session.execute(
        select(Reservation).where(Reservation.external_reservation_id == "evt-2")
    ).scalar_one()
    assert evt2.status == ReservationStatus.ACTIVE


def test_sync_respects_removal_safety_threshold(seeded_session):
    listing = _listing_for(seeded_session, "C22")

    months = [
        ("evt-1", "20260901", "20260905"),
        ("evt-2", "20260910", "20260915"),
        ("evt-3", "20260920", "20260925"),
    ]
    first_sync = _ics(*[_event(uid, ci, co) for uid, ci, co in months])
    sync_ical_feed(seeded_session, listing, first_sync)

    # Simulate a bad/partial fetch: every event vanished at once.
    result = sync_ical_feed(seeded_session, listing, _ics(), max_unexplained_cancellations=2)

    assert result.cancelled == 0
    assert result.warnings

    still_active = seeded_session.execute(
        select(Reservation).where(
            Reservation.apartment_id == listing.apartment_id,
            Reservation.status == ReservationStatus.ACTIVE,
        )
    ).scalars().all()
    assert len(still_active) == 3


def test_sync_status_cancelled_marks_reservation_cancelled(seeded_session):
    listing = _listing_for(seeded_session, "C22")

    sync_ical_feed(seeded_session, listing, _ics(_event("evt-1", "20260910", "20260915")))
    result = sync_ical_feed(
        seeded_session,
        listing,
        _ics(_event("evt-1", "20260910", "20260915", status="CANCELLED")),
    )

    assert result.cancelled == 1

    reservation = seeded_session.execute(
        select(Reservation).where(Reservation.external_reservation_id == "evt-1")
    ).scalar_one()
    assert reservation.status == ReservationStatus.CANCELLED


def test_sync_skips_event_without_uid(seeded_session):
    listing = _listing_for(seeded_session, "C22")

    ics = _ics(
        "BEGIN:VEVENT\nDTSTART;VALUE=DATE:20260910\nDTEND;VALUE=DATE:20260915\n"
        "SUMMARY:Reserved\nEND:VEVENT"
    )

    result = sync_ical_feed(seeded_session, listing, ics)

    assert result.created == 0
    assert result.events_seen == 1
    assert len(result.skipped) == 1


def test_sync_reports_conflict_instead_of_double_booking(seeded_session):
    listing = _listing_for(seeded_session, "C22")

    # Pre-existing reservation from a different source (e.g. Direct) on the same apartment.
    from gs_pms.availability import create_reservation

    create_reservation(
        seeded_session,
        apartment_id=listing.apartment_id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 12),
        check_out=datetime.date(2026, 9, 18),
    )

    ics = _ics(_event("evt-1", "20260910", "20260915"))
    result = sync_ical_feed(seeded_session, listing, ics)

    assert result.created == 0
    assert len(result.skipped) == 1

    all_evt1 = seeded_session.execute(
        select(Reservation).where(Reservation.external_reservation_id == "evt-1")
    ).scalars().all()
    assert len(all_evt1) == 0


def test_airbnb_conflict_with_booking_reservation_is_confirmed_not_flagged(seeded_session):
    from gs_pms.availability import create_reservation

    # Booking is primary and already has this stay recorded (e.g. via its own iCal sync).
    create_reservation(
        seeded_session,
        apartment_id=_apartment(seeded_session, "C22").id,
        channel=Channel.BOOKING,
        check_in=datetime.date(2026, 9, 10),
        check_out=datetime.date(2026, 9, 15),
    )

    # The host's synced Airbnb calendar mirrors the same block.
    airbnb_listing = _listing_for(seeded_session, "C22", channel=Channel.AIRBNB)
    ics = _ics(_event("airbnb-evt-1", "20260910", "20260915"))

    result = sync_ical_feed(seeded_session, airbnb_listing, ics)

    assert result.created == 0
    assert result.skipped == []
    assert len(result.confirmed_cross_channel) == 1
    assert not result.warnings

    all_airbnb = seeded_session.execute(
        select(Reservation).where(Reservation.external_reservation_id == "airbnb-evt-1")
    ).scalars().all()
    assert len(all_airbnb) == 0


def test_booking_conflict_with_other_channel_is_still_flagged(seeded_session):
    from gs_pms.availability import create_reservation

    # A Booking event colliding with something else is a real conflict worth a manual look -
    # Booking being primary means this asymmetry only forgives Airbnb, not the reverse.
    create_reservation(
        seeded_session,
        apartment_id=_apartment(seeded_session, "C22").id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 10),
        check_out=datetime.date(2026, 9, 15),
    )

    booking_listing = _listing_for(seeded_session, "C22", channel=Channel.BOOKING)
    ics = _ics(_event("booking-evt-1", "20260910", "20260915"))

    result = sync_ical_feed(seeded_session, booking_listing, ics)

    assert len(result.skipped) == 1
    assert result.confirmed_cross_channel == []
