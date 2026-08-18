import os

os.environ.setdefault("GS_PMS_DATABASE_URL", "sqlite:///./.test_gs_pms.db")
os.environ.setdefault("MANAGER_PASSWORD", "test-password")
os.environ.setdefault("ADMIN_PASSWORD", "test-password")
os.environ.setdefault("SESSION_SECRET", "test-secret-not-for-production")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from gs_pms.api.deps import get_session
from gs_pms.app import app
from gs_pms.db import init_db, make_session_factory
from gs_pms.seed import seed_portfolio, seed_users


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)
    factory = make_session_factory(engine)

    with factory() as session:
        seed_portfolio(session)
        seed_users(session)
        session.commit()

    def override_get_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session

    with TestClient(app) as test_client:
        test_client.post("/auth/login", json={"username": "admin", "password": "test-password"})
        yield test_client

    app.dependency_overrides.clear()


def _apartment_id(client: TestClient, code: str) -> str:
    apartments = client.get("/apartments").json()
    return next(a["id"] for a in apartments if a["code"] == code)


def _create_listing(client: TestClient, apartment_code: str, channel: str) -> dict:
    apartment_id = _apartment_id(client, apartment_code)
    response = client.post(
        "/channel-listings",
        json={"apartment_id": apartment_id, "channel": channel, "active": True},
    )
    assert response.status_code == 201, response.json()
    return response.json()


def test_channel_listing_response_includes_an_export_token(client):
    listing = _create_listing(client, "A5", "BOOKING")

    assert listing["export_token"]
    assert len(listing["export_token"]) > 20


def test_calendar_export_works_without_any_login(client):
    """The whole point: Booking.com/Airbnb fetch this directly, with no
    session cookie at all."""
    listing = _create_listing(client, "A5", "BOOKING")

    anon = TestClient(app)
    response = anon.get(f"/channel-listings/{listing['id']}/calendar.ics?token={listing['export_token']}")

    assert response.status_code == 200
    assert "text/calendar" in response.headers["content-type"]
    assert response.text.startswith("BEGIN:VCALENDAR")


def test_calendar_export_rejects_wrong_token(client):
    listing = _create_listing(client, "A5", "BOOKING")

    response = client.get(f"/channel-listings/{listing['id']}/calendar.ics?token=not-the-real-token")

    assert response.status_code == 404


def test_calendar_export_rejects_unknown_listing_id(client):
    response = client.get("/channel-listings/does-not-exist/calendar.ics?token=whatever")

    assert response.status_code == 404


def test_calendar_export_reflects_a_real_reservation(client):
    apartment_id = _apartment_id(client, "A5")
    listing = _create_listing(client, "A5", "BOOKING")

    # A DIRECT reservation should show up on Booking's export feed (it
    # didn't originate on Booking, so Booking needs to be told about it).
    reservation = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-10-01",
            "check_out": "2026-10-05",
        },
    )
    assert reservation.status_code == 201, reservation.json()

    ics = client.get(
        f"/channel-listings/{listing['id']}/calendar.ics?token={listing['export_token']}"
    ).text

    assert "DTSTART;VALUE=DATE:20261001" in ics
    assert "DTEND;VALUE=DATE:20261005" in ics
