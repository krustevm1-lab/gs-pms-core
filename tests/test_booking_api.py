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


def test_availability_search_works_without_any_login(client):
    anon = TestClient(app)

    response = anon.get("/book/availability?check_in=2026-09-01&check_out=2026-09-05")

    assert response.status_code == 200
    codes = {a["code"] for a in response.json()}
    assert "A5" in codes


def test_availability_search_rejects_bad_date_range(client):
    anon = TestClient(app)

    response = anon.get("/book/availability?check_in=2026-09-05&check_out=2026-09-01")

    assert response.status_code == 400


def test_submitting_a_request_works_without_any_login(client):
    apartment_id = _apartment_id(client, "A5")
    anon = TestClient(app)

    response = anon.post(
        "/book/requests",
        json={
            "apartment_id": apartment_id,
            "check_in": "2026-09-01",
            "check_out": "2026-09-05",
            "guest_name": "Ivo Petrov",
            "guest_phone": "+359888123456",
        },
    )

    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["status"] == "PENDING"
    assert body["apartment_code"] == "A5"


def test_booking_requests_list_requires_login(client):
    anon = TestClient(app)

    response = anon.get("/booking-requests")

    assert response.status_code == 401


def test_approving_a_request_creates_a_real_reservation(client):
    apartment_id = _apartment_id(client, "A5")
    anon = TestClient(app)
    submitted = anon.post(
        "/book/requests",
        json={
            "apartment_id": apartment_id,
            "check_in": "2026-09-01",
            "check_out": "2026-09-05",
            "guest_name": "Ivo Petrov",
        },
    ).json()

    pending = client.get("/booking-requests").json()
    assert len(pending) == 1
    assert pending[0]["id"] == submitted["id"]

    response = client.post(f"/booking-requests/{submitted['id']}/approve")

    assert response.status_code == 200, response.json()
    reservation = response.json()
    assert reservation["channel"] == "DIRECT"
    assert reservation["apartment_code"] == "A5"
    assert reservation["guest_name"] == "Ivo Petrov"

    # No longer pending.
    assert client.get("/booking-requests").json() == []


def test_rejecting_a_request_records_a_reason(client):
    apartment_id = _apartment_id(client, "A5")
    anon = TestClient(app)
    submitted = anon.post(
        "/book/requests",
        json={
            "apartment_id": apartment_id,
            "check_in": "2026-09-01",
            "check_out": "2026-09-05",
            "guest_name": "Ivo Petrov",
        },
    ).json()

    response = client.post(
        f"/booking-requests/{submitted['id']}/reject", json={"reason": "Apartment closed for renovation."}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "REJECTED"
    assert response.json()["notes"] == "Apartment closed for renovation."


def test_manager_can_approve_requests_too(client):
    apartment_id = _apartment_id(client, "A5")
    anon = TestClient(app)
    submitted = anon.post(
        "/book/requests",
        json={
            "apartment_id": apartment_id,
            "check_in": "2026-09-01",
            "check_out": "2026-09-05",
            "guest_name": "Ivo Petrov",
        },
    ).json()

    manager = TestClient(app)
    manager.__enter__()
    manager.post("/auth/login", json={"username": "manager", "password": "test-password"})

    response = manager.post(f"/booking-requests/{submitted['id']}/approve")

    assert response.status_code == 200
    manager.__exit__(None, None, None)
