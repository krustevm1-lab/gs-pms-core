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
from gs_pms.housekeeping import cleaner_token
from gs_pms.seed import seed_portfolio, seed_users

TODAY = datetime.date.today()


@pytest.fixture()
def client():
    """Never logs in - this file is specifically testing that the cleaner
    routes work without a session, so the fixture's own client stays
    anonymous. A separate manual-enter/exit admin client (matching
    test_owner_ledger_api.py's pattern for a second simultaneous actor)
    handles setup/verification that does need auth."""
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
        yield test_client

    app.dependency_overrides.clear()


def _create_reservation(admin: TestClient, check_in: datetime.date, check_out: datetime.date) -> dict:
    apartment_id = next(a["id"] for a in admin.get("/apartments").json() if a["code"] == "A5")
    return admin.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "DIRECT",
            "check_in": check_in.isoformat(),
            "check_out": check_out.isoformat(),
            "guest_name": "Cleaner Test Guest",
        },
    ).json()


def test_cleaner_list_requires_no_login_but_needs_a_valid_token(client: TestClient):
    today = TODAY.isoformat()

    # No token at all - a validation error, not a 401 (this route has no
    # session concept to reject).
    assert client.get("/housekeeping-cleaner", params={"date": today}).status_code == 422

    # Wrong token - same 404 as calendar_export.py uses for a bad token,
    # not a 403 that would confirm the endpoint exists to a guesser.
    assert client.get("/housekeeping-cleaner", params={"token": "wrong", "date": today}).status_code == 404

    # Correct token, no session cookie anywhere.
    response = client.get("/housekeeping-cleaner", params={"token": cleaner_token(), "date": today})
    assert response.status_code == 200


def test_cleaner_list_is_scoped_to_the_requested_day(client: TestClient):
    admin = TestClient(app)
    admin.__enter__()
    admin.post("/auth/login", json={"username": "admin", "password": "test-password"})
    departing = _create_reservation(admin, TODAY - datetime.timedelta(days=2), TODAY)
    later = _create_reservation(admin, TODAY + datetime.timedelta(days=5), TODAY + datetime.timedelta(days=7))
    admin.__exit__(None, None, None)

    today_items = client.get(
        "/housekeeping-cleaner", params={"token": cleaner_token(), "date": TODAY.isoformat()}
    ).json()

    assert any(i["reservation_id"] == departing["id"] for i in today_items)
    assert not any(i["reservation_id"] == later["id"] for i in today_items)


def test_cleaner_can_mark_clean_and_it_shows_up_on_the_manager_view(client: TestClient):
    admin = TestClient(app)
    admin.__enter__()
    admin.post("/auth/login", json={"username": "admin", "password": "test-password"})
    reservation = _create_reservation(admin, TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))
    token = cleaner_token()

    response = client.post(
        f"/housekeeping-cleaner/{reservation['id']}/DEPARTURE/mark-clean", params={"token": token}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "DONE"

    items = admin.get("/housekeeping").json()
    match = next(i for i in items if i["reservation_id"] == reservation["id"] and i["task_type"] == "DEPARTURE")
    assert match["status"] == "DONE"

    admin.__exit__(None, None, None)


def test_cleaner_can_undo_a_mark_clean(client: TestClient):
    admin = TestClient(app)
    admin.__enter__()
    admin.post("/auth/login", json={"username": "admin", "password": "test-password"})
    reservation = _create_reservation(admin, TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))
    token = cleaner_token()
    client.post(f"/housekeeping-cleaner/{reservation['id']}/DEPARTURE/mark-clean", params={"token": token})

    response = client.post(
        f"/housekeeping-cleaner/{reservation['id']}/DEPARTURE/mark-pending", params={"token": token}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "PENDING"

    admin.__exit__(None, None, None)


def test_cleaner_mark_clean_with_bad_token_is_rejected(client: TestClient):
    admin = TestClient(app)
    admin.__enter__()
    admin.post("/auth/login", json={"username": "admin", "password": "test-password"})
    reservation = _create_reservation(admin, TODAY - datetime.timedelta(days=2), TODAY + datetime.timedelta(days=1))
    admin.__exit__(None, None, None)

    response = client.post(
        f"/housekeeping-cleaner/{reservation['id']}/DEPARTURE/mark-clean", params={"token": "wrong"}
    )

    assert response.status_code == 404


def test_admin_can_fetch_the_cleaner_link_token(client: TestClient):
    client.post("/auth/login", json={"username": "admin", "password": "test-password"})

    response = client.get("/housekeeping/cleaner-link")

    assert response.status_code == 200
    assert response.json()["token"] == cleaner_token()


def test_cleaner_link_token_requires_auth_to_fetch(client: TestClient):
    response = client.get("/housekeeping/cleaner-link")

    assert response.status_code == 401
