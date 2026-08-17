import os

os.environ.setdefault("GS_PMS_DATABASE_URL", "sqlite:///./.test_gs_pms.db")
os.environ.setdefault("SESSION_SECRET", "test-secret-not-for-production")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from gs_pms.api.deps import get_session
from gs_pms.app import app
from gs_pms.db import init_db, make_session_factory
from gs_pms.seed import seed_portfolio, seed_users

# Admin-only pages (technical/system config) vs pages both roles can reach
# (day-to-day operations) - see app.py's _admin_only vs _protected wiring.
ADMIN_ONLY_ENDPOINTS = ["/audit", "/sync-runs", "/channel-listings", "/oversight/summary", "/users"]
SHARED_ENDPOINTS = ["/apartments", "/reservations", "/kamm/unmatched", "/dashboard/summary", "/shared-queue"]


@pytest.fixture()
def client_factory(monkeypatch: pytest.MonkeyPatch):
    """Returns a function that logs in as either role and hands back an
    authenticated TestClient - both accounts share one seeded database, same
    as the real app."""
    # monkeypatch (not os.environ.setdefault) - another test module's own
    # setdefault may have already claimed these names with a different
    # value depending on import order (see test_auth.py's anon_client).
    monkeypatch.setenv("MANAGER_PASSWORD", "test-manager-password")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")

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

    from gs_pms import scheduler

    monkeypatch.setattr(scheduler, "new_session", factory)
    monkeypatch.setattr(scheduler, "get_gmail_service", lambda: object())
    monkeypatch.setattr(scheduler, "fetch_messages", lambda service, query, **kwargs: [])

    clients: list[TestClient] = []

    def _login_as(username: str) -> TestClient:
        password = "test-manager-password" if username == "manager" else "test-admin-password"
        test_client = TestClient(app)
        test_client.__enter__()
        clients.append(test_client)
        response = test_client.post("/auth/login", json={"username": username, "password": password})
        assert response.json()["authenticated"] is True, response.json()
        return test_client

    yield _login_as

    for c in clients:
        c.__exit__(None, None, None)
    app.dependency_overrides.clear()


def test_manager_is_blocked_from_admin_only_pages(client_factory):
    manager = client_factory("manager")

    for path in ADMIN_ONLY_ENDPOINTS:
        response = manager.get(path)
        assert response.status_code == 403, f"{path} should be admin-only, got {response.status_code}"


def test_manager_can_reach_operational_pages(client_factory):
    manager = client_factory("manager")

    for path in SHARED_ENDPOINTS:
        response = manager.get(path)
        assert response.status_code == 200, f"{path} should be reachable by Manager, got {response.status_code}"


def test_admin_can_reach_everything(client_factory):
    admin = client_factory("admin")

    for path in ADMIN_ONLY_ENDPOINTS + SHARED_ENDPOINTS:
        response = admin.get(path)
        assert response.status_code == 200, f"{path} should be reachable by Admin, got {response.status_code}"


def test_manager_can_still_trigger_gmail_sync(client_factory):
    """Gmail sync buttons live on the Manager-accessible KAMM Review page -
    triggering a sync is an operational action, not system config."""
    manager = client_factory("manager")

    response = manager.post("/gmail/sync-kamm-notifications")

    assert response.status_code == 200
