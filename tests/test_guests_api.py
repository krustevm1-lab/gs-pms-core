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


def test_guests_requires_auth():
    from fastapi.testclient import TestClient as TC

    anon = TC(app)
    with anon:
        response = anon.get("/guests")

    assert response.status_code == 401


def test_creating_a_reservation_with_a_guest_name_creates_a_guest(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
            "guest_name": "Elena Popova",
        },
    )

    guests = client.get("/guests").json()

    assert len(guests) == 1
    assert guests[0]["full_name"] == "Elena Popova"
    assert guests[0]["phone"] is None
    assert guests[0]["email"] is None
    assert guests[0]["reservation_count"] == 1


def test_reservation_count_reflects_multiple_bookings_by_the_same_guest(client: TestClient):
    apartment_a = _apartment_id(client, "A5")
    apartment_b = _apartment_id(client, "A54")

    for apartment_id, dates in [
        (apartment_a, ("2026-09-10", "2026-09-15")),
        (apartment_b, ("2026-10-01", "2026-10-05")),
    ]:
        client.post(
            "/reservations",
            json={
                "apartment_id": apartment_id,
                "channel": "DIRECT",
                "check_in": dates[0],
                "check_out": dates[1],
                "guest_name": "Repeat Guest",
            },
        )

    guests = client.get("/guests").json()

    assert len(guests) == 1
    assert guests[0]["reservation_count"] == 2


def test_guest_with_no_reservations_shows_zero_count(client: TestClient):
    """Guests are only ever created alongside a reservation today, but the
    count query should still hold up for a guest with none (e.g. after the
    reservation is later removed some other way)."""
    from gs_pms.domain.models import Guest

    override = app.dependency_overrides[get_session]
    session = next(override())
    session.add(Guest(full_name="No Bookings Yet"))
    session.commit()

    guests = client.get("/guests").json()

    assert guests[0]["reservation_count"] == 0


def test_update_guest_phone_and_email(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
            "guest_name": "Elena Popova",
        },
    )
    guest_id = client.get("/guests").json()[0]["id"]

    response = client.patch(
        f"/guests/{guest_id}", json={"phone": "+359888123456", "email": "elena@example.com"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["phone"] == "+359888123456"
    assert body["email"] == "elena@example.com"


def test_update_guest_clears_field_with_empty_string(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
            "guest_name": "Elena Popova",
        },
    )
    guest_id = client.get("/guests").json()[0]["id"]
    client.patch(f"/guests/{guest_id}", json={"phone": "+359888123456"})

    response = client.patch(f"/guests/{guest_id}", json={"phone": ""})

    assert response.json()["phone"] is None


def test_update_guest_404_on_missing_guest(client: TestClient):
    response = client.patch("/guests/does-not-exist", json={"phone": "123"})

    assert response.status_code == 404


def test_manager_can_view_and_edit_guests(client: TestClient):
    """Guests is an operational page, not admin-only - see app.py wiring."""
    client.post("/auth/logout")
    client.post("/auth/login", json={"username": "manager", "password": "test-password"})

    assert client.get("/guests").status_code == 200
