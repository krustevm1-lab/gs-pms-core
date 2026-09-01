import datetime

from sqlalchemy import select

from gs_pms.availability import cancel_reservation, create_reservation
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment, ChannelListing
from gs_pms.ical_export import build_channel_listing_calendar, export_token, verify_export_token


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def _listing_for(session, code: str, channel: Channel) -> ChannelListing:
    apartment = _apartment(session, code)
    listing = ChannelListing(apartment_id=apartment.id, channel=channel)
    session.add(listing)
    session.flush()
    return listing


def _dtstart_lines(ics: str) -> list[str]:
    # A bare substring check on the whole ics document is a landmine: DTSTAMP
    # always carries today's real date, so a test date matching "today" (as
    # 2026-09-01 did the day this was found) makes a correct export look
    # wrong. Scope the check to DTSTART lines specifically.
    return [line for line in ics.splitlines() if line.startswith("DTSTART")]


def test_export_excludes_reservations_from_the_requesting_channel(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    booking_listing = _listing_for(seeded_session, "A5", Channel.BOOKING)

    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.BOOKING,
        check_in=datetime.date(2026, 9, 1), check_out=datetime.date(2026, 9, 3),
    )
    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.AIRBNB,
        check_in=datetime.date(2026, 9, 10), check_out=datetime.date(2026, 9, 12),
    )
    seeded_session.commit()

    ics = build_channel_listing_calendar(seeded_session, booking_listing).decode()
    dtstarts = _dtstart_lines(ics)

    assert ics.count("BEGIN:VEVENT") == 1
    assert any("20260910" in line for line in dtstarts)
    assert not any("20260901" in line for line in dtstarts)


def test_export_includes_direct_reservations(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    booking_listing = _listing_for(seeded_session, "A5", Channel.BOOKING)

    create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 5), check_out=datetime.date(2026, 9, 7),
    )
    seeded_session.commit()

    ics = build_channel_listing_calendar(seeded_session, booking_listing).decode()

    assert ics.count("BEGIN:VEVENT") == 1
    assert "20260905" in ics


def test_export_excludes_cancelled_reservations(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    booking_listing = _listing_for(seeded_session, "A5", Channel.BOOKING)

    reservation = create_reservation(
        seeded_session, apartment_id=a5.id, channel=Channel.AIRBNB,
        check_in=datetime.date(2026, 9, 15), check_out=datetime.date(2026, 9, 18),
    )
    cancel_reservation(seeded_session, reservation)
    seeded_session.commit()

    ics = build_channel_listing_calendar(seeded_session, booking_listing).decode()

    assert ics.count("BEGIN:VEVENT") == 0


def test_export_only_covers_the_listings_own_apartment(seeded_session):
    a5 = _apartment(seeded_session, "A5")
    c22 = _apartment(seeded_session, "C22")
    booking_listing = _listing_for(seeded_session, "A5", Channel.BOOKING)

    create_reservation(
        seeded_session, apartment_id=c22.id, channel=Channel.AIRBNB,
        check_in=datetime.date(2026, 9, 20), check_out=datetime.date(2026, 9, 22),
    )
    seeded_session.commit()

    ics = build_channel_listing_calendar(seeded_session, booking_listing).decode()

    assert ics.count("BEGIN:VEVENT") == 0


def test_token_is_stable_and_verifiable(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "test-secret")

    token = export_token("listing-123")

    assert token == export_token("listing-123")
    assert verify_export_token("listing-123", token)
    assert not verify_export_token("listing-123", "wrong-token")
    assert not verify_export_token("some-other-listing", token)
