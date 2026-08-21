import datetime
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

TODAY = datetime.date.today()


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


def _create_reservation(client: TestClient, apartment_code: str, check_in: datetime.date, check_out: datetime.date) -> dict:
    apartment_id = _apartment_id(client, apartment_code)
    return client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": check_in.isoformat(),
            "check_out": check_out.isoformat(),
            "guest_name": "Housekeeping Test Guest",
        },
    ).json()


def test_checkout_within_window_appears_as_pending_departure_task(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=2))

    items = client.get("/housekeeping").json()

    match = next(
        i for i in items if i["reservation_id"] == reservation["id"] and i["task_type"] == "DEPARTURE"
    )
    assert match["status"] == "PENDING"
    assert match["apartment_code"] == "A5"
    assert match["guest_name"] == "Housekeeping Test Guest"
    assert match["completed_at"] is None


def test_checkin_within_window_appears_as_an_arrival_task(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY + datetime.timedelta(days=1), TODAY + datetime.timedelta(days=3))

    items = client.get("/housekeeping").json()

    match = next(
        i for i in items if i["reservation_id"] == reservation["id"] and i["task_type"] == "ARRIVAL"
    )
    assert match["status"] == "PENDING"


def test_checkout_far_outside_window_does_not_appear(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY + datetime.timedelta(days=88), TODAY + datetime.timedelta(days=90))

    items = client.get("/housekeeping").json()

    assert not any(i["reservation_id"] == reservation["id"] for i in items)


def test_explicit_date_range_overrides_default_window(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY + datetime.timedelta(days=88), TODAY + datetime.timedelta(days=90))

    items = client.get(
        "/housekeeping",
        params={
            "from_date": (TODAY + datetime.timedelta(days=80)).isoformat(),
            "to_date": (TODAY + datetime.timedelta(days=100)).isoformat(),
        },
    ).json()

    assert any(i["reservation_id"] == reservation["id"] for i in items)


def test_cancelled_reservation_does_not_appear(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=2))
    client.post(f"/reservations/{reservation['id']}/cancel")

    items = client.get("/housekeeping").json()

    assert not any(i["reservation_id"] == reservation["id"] for i in items)


def test_mark_clean_sets_done_status(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))

    response = client.post(
        f"/housekeeping/{reservation['id']}/DEPARTURE/mark-clean", json={"notes": "Ready for next guest"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "DONE"
    assert body["notes"] == "Ready for next guest"
    assert body["completed_at"] is not None

    items = client.get("/housekeeping").json()
    match = next(i for i in items if i["reservation_id"] == reservation["id"] and i["task_type"] == "DEPARTURE")
    assert match["status"] == "DONE"


def test_mark_clean_twice_updates_in_place(client: TestClient):
    """Second mark-clean must update the existing row, not violate the
    unique constraint on (reservation_id, task_type)."""
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))

    client.post(f"/housekeeping/{reservation['id']}/DEPARTURE/mark-clean", json={"notes": "First pass"})
    response = client.post(f"/housekeeping/{reservation['id']}/DEPARTURE/mark-clean", json={"notes": "Redone"})

    assert response.status_code == 200
    assert response.json()["notes"] == "Redone"


def test_arrival_and_departure_are_independent_tasks(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))

    client.post(f"/housekeeping/{reservation['id']}/DEPARTURE/mark-clean", json={})

    items = client.get("/housekeeping").json()
    arrival = next(i for i in items if i["reservation_id"] == reservation["id"] and i["task_type"] == "ARRIVAL")
    departure = next(i for i in items if i["reservation_id"] == reservation["id"] and i["task_type"] == "DEPARTURE")

    assert arrival["status"] == "PENDING"
    assert departure["status"] == "DONE"


def test_mark_pending_reverts_a_done_task(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))
    client.post(f"/housekeeping/{reservation['id']}/DEPARTURE/mark-clean", json={})

    response = client.post(f"/housekeeping/{reservation['id']}/DEPARTURE/mark-pending")

    assert response.json()["status"] == "PENDING"
    assert response.json()["completed_at"] is None


def test_mark_clean_404_on_missing_reservation(client: TestClient):
    response = client.post("/housekeeping/does-not-exist/DEPARTURE/mark-clean", json={})

    assert response.status_code == 404


def test_recent_activity_endpoint_returns_completed_tasks(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))
    client.post(f"/housekeeping/{reservation['id']}/DEPARTURE/mark-clean", json={"notes": "done"})

    activity = client.get("/housekeeping/activity").json()

    assert any(a["reservation_id"] == reservation["id"] for a in activity)


def test_setting_departure_hour_shows_up_on_the_task(client: TestClient):
    reservation = _create_reservation(client, "A5", TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))

    response = client.patch(f"/reservations/{reservation['id']}", json={"check_out_time": "11:00:00"})
    assert response.status_code == 200

    items = client.get("/housekeeping").json()
    match = next(i for i in items if i["reservation_id"] == reservation["id"] and i["task_type"] == "DEPARTURE")
    assert match["hour"] == "11:00:00"


def test_manager_can_use_housekeeping(client: TestClient):
    """Operational page, not admin-only - see app.py wiring."""
    client.post("/auth/logout")
    client.post("/auth/login", json={"username": "manager", "password": "test-password"})

    assert client.get("/housekeeping").status_code == 200


def test_housekeeping_requires_auth():
    from fastapi.testclient import TestClient as TC

    anon = TC(app)
    with anon:
        response = anon.get("/housekeeping")

    assert response.status_code == 401
