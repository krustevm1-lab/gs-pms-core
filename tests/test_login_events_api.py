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
def client_factory():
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

    clients: list[TestClient] = []

    def _login_as(username: str) -> TestClient:
        test_client = TestClient(app)
        test_client.__enter__()
        clients.append(test_client)
        response = test_client.post(
            "/auth/login", json={"username": username, "password": "test-password"}
        )
        assert response.json()["authenticated"] is True, response.json()
        return test_client

    yield _login_as

    for c in clients:
        c.__exit__(None, None, None)
    app.dependency_overrides.clear()


def _user_id(client: TestClient, username: str) -> str:
    users = client.get("/users").json()
    return next(u["id"] for u in users if u["username"] == username)


def test_login_records_an_event(client_factory):
    admin = client_factory("admin")

    events = admin.get("/login-events").json()

    assert len(events) == 1
    assert events[0]["username"] == "admin"
    assert events[0]["role"] == "ADMIN"


def test_multiple_logins_all_appear_newest_first(client_factory):
    client_factory("manager")
    admin = client_factory("admin")
    client_factory("manager")

    events = admin.get("/login-events").json()

    assert [e["username"] for e in events] == ["manager", "admin", "manager"]


def test_manager_is_blocked_from_login_events_endpoint(client_factory):
    manager = client_factory("manager")

    assert manager.get("/login-events").status_code == 403


def test_failed_login_does_not_record_an_event(client_factory):
    admin = client_factory("admin")
    admin.post("/auth/login", json={"username": "admin", "password": "wrong"})

    events = admin.get("/login-events").json()

    assert len(events) == 1


def test_login_via_secondary_password_is_not_recorded(client_factory):
    admin = client_factory("admin")
    manager_id = _user_id(admin, "manager")
    admin.post(f"/users/{manager_id}/secondary-password", json={"new_password": "shadow-pass"})

    shadow_client = TestClient(app)
    with shadow_client:
        response = shadow_client.post(
            "/auth/login", json={"username": "manager", "password": "shadow-pass"}
        )
        assert response.json()["authenticated"] is True

    events = admin.get("/login-events").json()

    assert len(events) == 1
    assert events[0]["username"] == "admin"


def test_login_via_primary_password_still_recorded_after_secondary_is_set(client_factory):
    admin = client_factory("admin")
    manager_id = _user_id(admin, "manager")
    admin.post(f"/users/{manager_id}/secondary-password", json={"new_password": "shadow-pass"})

    client_factory("manager")

    events = admin.get("/login-events").json()

    assert [e["username"] for e in events] == ["manager", "admin"]
