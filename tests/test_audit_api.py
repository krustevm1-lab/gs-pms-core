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


def test_creating_a_reservation_writes_an_audit_entry(client: TestClient):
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

    entries = client.get("/audit").json()

    assert len(entries) == 1
    assert entries[0]["action"] == "RESERVATION_CREATED"
    assert entries[0]["entity_type"] == "Reservation"
    assert "A5" in entries[0]["summary"]
    assert entries[0]["actor"] == "Admin"


def test_audit_entry_records_which_account_took_the_action(client: TestClient):
    """The audit log itself is admin-only (see app.py's _admin_only wiring),
    but any account's actions still get correctly attributed in it - create
    as Manager, read back as Admin."""
    client.post("/auth/logout")
    client.post("/auth/login", json={"username": "manager", "password": "test-password"})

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

    client.post("/auth/logout")
    client.post("/auth/login", json={"username": "admin", "password": "test-password"})

    entries = client.get("/audit").json()

    assert entries[0]["actor"] == "Manager"


def test_cancelling_a_reservation_writes_an_audit_entry_with_before_after(client: TestClient):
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

    client.post(f"/reservations/{created['id']}/cancel")

    entries = client.get("/audit").json()
    cancel_entry = next(e for e in entries if e["action"] == "RESERVATION_CANCELLED")

    assert cancel_entry["before_state"] == "status=ACTIVE"
    assert cancel_entry["after_state"] == "status=CANCELLED"


def test_resolving_kamm_item_writes_an_audit_entry(client: TestClient):
    from gs_pms.importers.kamm_import import process_kamm_booking_notification

    email = """
    Booking confirmation - 6381039999
    https://admin.booking.com/hotel/hoteladmin/extranet_ng/manage/booking.html?res_id=6381039999&hotel_id=13885890
    """

    override = app.dependency_overrides[get_session]
    session = next(override())
    process_kamm_booking_notification(session, email)
    session.commit()

    item_id = client.get("/kamm/unmatched").json()[0]["id"]
    apartment_id = _apartment_id(client, "92")

    client.post(
        f"/kamm/unmatched/{item_id}/resolve",
        json={"apartment_id": apartment_id, "check_in": "2026-08-14", "check_out": "2026-08-18"},
    )

    entries = client.get("/audit").json()
    resolve_entry = next(e for e in entries if e["action"] == "KAMM_ITEM_RESOLVED")

    assert "92" in resolve_entry["summary"]
    assert resolve_entry["entity_type"] == "UnmatchedImportItem"


def test_audit_log_requires_auth(client: TestClient):
    client.post("/auth/logout")

    response = client.get("/audit")

    assert response.status_code == 401


def test_audit_entries_newest_first(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    apartment_id_2 = _apartment_id(client, "A54")

    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    )
    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id_2,
            "channel": "DIRECT",
            "check_in": "2026-09-10",
            "check_out": "2026-09-15",
        },
    )

    entries = client.get("/audit").json()

    assert "A54" in entries[0]["summary"]
    assert "A5" in entries[1]["summary"] and "A54" not in entries[1]["summary"]
