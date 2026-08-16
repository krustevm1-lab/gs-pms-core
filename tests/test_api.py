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


def test_health_check(client: TestClient):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_list_apartments_returns_seeded_portfolio(client: TestClient):
    response = client.get("/apartments")

    assert response.status_code == 200
    codes = {a["code"] for a in response.json()}
    assert len(codes) == 17
    assert "A54" in codes


def test_create_and_list_reservation(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    create_response = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    )

    assert create_response.status_code == 201
    body = create_response.json()
    assert body["apartment_code"] == "A5"
    assert body["status"] == "ACTIVE"

    list_response = client.get("/reservations", params={"apartment_id": apartment_id})
    assert len(list_response.json()) == 1


def test_create_reservation_with_guest_name(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    response = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
            "guest_name": "Jane Doe",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["guest_name"] == "Jane Doe"

    listed = client.get("/reservations", params={"apartment_id": apartment_id}).json()
    assert listed[0]["guest_name"] == "Jane Doe"


def test_reservation_without_guest_name_returns_null(client: TestClient):
    apartment_id = _apartment_id(client, "A61")

    response = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    )

    assert response.json()["guest_name"] is None


def test_update_reservation_sets_guest_name_after_creation(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    created = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "BOOKING",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    ).json()
    assert created["guest_name"] is None

    response = client.patch(
        f"/reservations/{created['id']}", json={"guest_name": "Late-Known Guest"}
    )

    assert response.status_code == 200
    assert response.json()["guest_name"] == "Late-Known Guest"

    listed = client.get("/reservations", params={"apartment_id": apartment_id}).json()
    assert listed[0]["guest_name"] == "Late-Known Guest"


def test_update_reservation_can_clear_guest_name(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    created = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
            "guest_name": "Someone",
        },
    ).json()

    response = client.patch(f"/reservations/{created['id']}", json={"guest_name": ""})

    assert response.json()["guest_name"] is None


def test_update_reservation_writes_audit_entry(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    created = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "BOOKING",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    ).json()

    client.patch(f"/reservations/{created['id']}", json={"guest_name": "Audited Guest"})

    entries = client.get("/audit").json()
    entry = next(e for e in entries if e["action"] == "RESERVATION_UPDATED")

    assert "guest=Audited Guest" in entry["after_state"]


def test_update_nonexistent_reservation_returns_404(client: TestClient):
    response = client.patch("/reservations/does-not-exist", json={"guest_name": "X"})

    assert response.status_code == 404


def test_create_reservation_with_price_commission(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    response = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
            "price": 450,
            "commission": 45.5,
            "currency": "BGN",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["price"] == "450"
    assert body["commission"] == "45.5"
    assert body["currency"] == "BGN"


def test_conflicting_reservation_returns_409(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    payload = {
        "apartment_id": apartment_id,
        "channel": "DIRECT",
        "check_in": "2026-09-10",
        "check_out": "2026-09-15",
    }
    client.post("/reservations", json=payload)

    overlapping = {**payload, "check_in": "2026-09-12", "check_out": "2026-09-18"}
    response = client.post("/reservations", json=overlapping)

    assert response.status_code == 409


def test_checkout_day_does_not_block_same_day_checkin_via_api(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    )

    response = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-15",
            "check_out": "2026-09-18",
        },
    )

    assert response.status_code == 201


def test_cancel_reservation(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    created = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    ).json()

    response = client.post(f"/reservations/{created['id']}/cancel")

    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"


def test_kamm_unmatched_queue_and_resolve(client: TestClient):
    from gs_pms.importers.kamm_import import process_kamm_booking_notification

    email = """
    Booking.com - Нова резервация! (6381039999, петък, 14 август 2026 г.)
    Booking confirmation — 6381039999
    https://admin.booking.com/hotel/hoteladmin/extranet_ng/manage/booking.html?res_id=6381039999&hotel_id=13885890
    """

    # Reuse the same in-memory DB the client is bound to by going through the override.
    override = app.dependency_overrides[get_session]
    session_gen = override()
    session = next(session_gen)
    process_kamm_booking_notification(session, email)
    session.commit()

    response = client.get("/kamm/unmatched")
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    item_id = items[0]["id"]

    apartment_id = _apartment_id(client, "92")

    resolve_response = client.post(
        f"/kamm/unmatched/{item_id}/resolve",
        json={
            "apartment_id": apartment_id,
            "check_in": "2026-08-14",
            "check_out": "2026-08-18",
        },
    )

    assert resolve_response.status_code == 200
    assert resolve_response.json()["status"] == "RESOLVED"
