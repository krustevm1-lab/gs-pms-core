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
    """Same shared-in-memory-db pattern as test_roles.py's client_factory -
    multiple TestClient instances (one per logged-in account), one app-level
    get_session override so they all see the same data."""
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


def test_admin_can_list_users(client_factory):
    admin = client_factory("admin")

    response = admin.get("/users")

    assert response.status_code == 200
    usernames = {u["username"] for u in response.json()}
    assert usernames == {"manager", "admin"}


def test_manager_is_blocked_from_users_endpoint(client_factory):
    manager = client_factory("manager")

    assert manager.get("/users").status_code == 403


def test_deactivating_manager_blocks_their_existing_session_immediately(client_factory):
    admin = client_factory("admin")
    manager = client_factory("manager")

    # Manager can use the app before being deactivated.
    assert manager.get("/apartments").status_code == 200

    manager_id = _user_id(admin, "manager")
    response = admin.patch(f"/users/{manager_id}", json={"active": False})

    assert response.status_code == 200
    assert response.json()["active"] is False

    # Same already-issued session cookie as above, now rejected - the kill
    # switch works instantly, not just on the next login attempt.
    assert manager.get("/apartments").status_code == 401


def test_reactivating_restores_access(client_factory):
    admin = client_factory("admin")
    manager = client_factory("manager")

    manager_id = _user_id(admin, "manager")
    admin.patch(f"/users/{manager_id}", json={"active": False})
    assert manager.get("/apartments").status_code == 401

    admin.patch(f"/users/{manager_id}", json={"active": True})

    assert manager.get("/apartments").status_code == 200


def test_deactivated_account_cannot_log_in(client_factory):
    admin = client_factory("admin")
    manager_id = _user_id(admin, "manager")
    admin.patch(f"/users/{manager_id}", json={"active": False})

    fresh_client = TestClient(app)
    with fresh_client:
        response = fresh_client.post(
            "/auth/login", json={"username": "manager", "password": "test-password"}
        )

    assert response.json()["authenticated"] is False


def test_admin_cannot_deactivate_their_own_account(client_factory):
    admin = client_factory("admin")
    admin_id = _user_id(admin, "admin")

    response = admin.patch(f"/users/{admin_id}", json={"active": False})

    assert response.status_code == 400


def test_toggling_access_writes_an_audit_entry(client_factory):
    admin = client_factory("admin")
    manager_id = _user_id(admin, "manager")

    admin.patch(f"/users/{manager_id}", json={"active": False})

    entries = admin.get("/audit").json()
    entry = next(e for e in entries if e["action"] == "USER_ACCESS_TOGGLED")
    assert "Deactivated" in entry["summary"]
    assert entry["actor"] == "Admin"
