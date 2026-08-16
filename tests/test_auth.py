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
from gs_pms.domain.enums import SyncJobType
from gs_pms.domain.models import SyncRun
from gs_pms.seed import seed_portfolio, seed_users
from sqlalchemy import select
from gs_pms import scheduler
from gs_pms.api.routers import auth as auth_router


@pytest.fixture()
def anon_client(monkeypatch: pytest.MonkeyPatch):
    """A client that has NOT logged in - for testing the auth gate itself."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)
    factory = make_session_factory(engine)

    # monkeypatch (not os.environ directly) - os.environ is process-global,
    # and other test modules' own setdefault calls may have already claimed
    # these names with a different value depending on module import order.
    # This file specifically tests that the two accounts have distinct,
    # independent passwords, so it needs to guarantee its own values here
    # without leaking them into whichever test module happens to run next.
    monkeypatch.setenv("MANAGER_PASSWORD", "test-manager-password")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-admin-password")

    with factory() as session:
        seed_portfolio(session)
        seed_users(session)
        session.commit()

    def override_get_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session

    # Every successful login now fires run_all_syncs_if_stale as a
    # background task (see routers/auth.py). Left unmocked, that would call
    # the real get_gmail_service() - which on a machine that's completed the
    # real OAuth flow (this one has) would make an actual Gmail API call as
    # a side effect of running the test suite. Point it at this fixture's
    # own in-memory engine and stub Gmail/iCal out, matching every other
    # test module's "stay fully offline" convention.
    monkeypatch.setattr(scheduler, "new_session", factory)
    monkeypatch.setattr(scheduler, "get_gmail_service", lambda: object())
    monkeypatch.setattr(scheduler, "fetch_messages", lambda service, query, **kwargs: [])

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()


def test_protected_route_rejects_unauthenticated_request(anon_client: TestClient):
    response = anon_client.get("/apartments")

    assert response.status_code == 401


def test_health_check_does_not_require_auth(anon_client: TestClient):
    response = anon_client.get("/health")

    assert response.status_code == 200


def test_wrong_password_does_not_authenticate(anon_client: TestClient):
    response = anon_client.post(
        "/auth/login", json={"username": "admin", "password": "not-the-password"}
    )

    assert response.status_code == 200
    assert response.json()["authenticated"] is False

    protected = anon_client.get("/apartments")
    assert protected.status_code == 401


def test_unknown_username_does_not_authenticate(anon_client: TestClient):
    response = anon_client.post(
        "/auth/login", json={"username": "nobody", "password": "irrelevant"}
    )

    assert response.status_code == 200
    assert response.json()["authenticated"] is False


def test_admin_login_authenticates_and_unlocks_protected_routes(anon_client: TestClient):
    login_response = anon_client.post(
        "/auth/login", json={"username": "admin", "password": "test-admin-password"}
    )

    body = login_response.json()
    assert body["authenticated"] is True
    assert body["user"]["display_name"] == "Admin"
    assert body["user"]["role"] == "ADMIN"

    protected = anon_client.get("/apartments")
    assert protected.status_code == 200


def test_manager_login_authenticates_with_its_own_password(anon_client: TestClient):
    login_response = anon_client.post(
        "/auth/login", json={"username": "manager", "password": "test-manager-password"}
    )

    body = login_response.json()
    assert body["authenticated"] is True
    assert body["user"]["display_name"] == "Manager"
    assert body["user"]["role"] == "MANAGER"


def test_admin_password_does_not_work_for_manager_account(anon_client: TestClient):
    response = anon_client.post(
        "/auth/login", json={"username": "manager", "password": "test-admin-password"}
    )

    assert response.json()["authenticated"] is False


def test_session_endpoint_reflects_login_state(anon_client: TestClient):
    before = anon_client.get("/auth/session")
    assert before.json()["authenticated"] is False
    assert before.json()["user"] is None

    anon_client.post("/auth/login", json={"username": "admin", "password": "test-admin-password"})

    after = anon_client.get("/auth/session")
    assert after.json()["authenticated"] is True
    assert after.json()["user"]["username"] == "admin"


def test_logout_revokes_access(anon_client: TestClient):
    anon_client.post("/auth/login", json={"username": "admin", "password": "test-admin-password"})
    assert anon_client.get("/apartments").status_code == 200

    anon_client.post("/auth/logout")

    assert anon_client.get("/apartments").status_code == 401


def test_login_cookie_defaults_to_lax_not_secure(anon_client: TestClient):
    """Default (GS_PMS_SECURE_COOKIES unset, matching local dev and every
    other test) - same-site Lax, no Secure flag. This is what makes the
    cookie work over plain http://localhost and inside TestClient itself
    (which talks over plain http://testserver, not real TLS)."""
    response = anon_client.post(
        "/auth/login", json={"username": "admin", "password": "test-admin-password"}
    )
    set_cookie = response.headers.get("set-cookie", "").lower()
    assert "samesite=lax" in set_cookie
    assert "secure" not in set_cookie


def test_login_cookie_is_cross_site_when_secure_cookies_enabled(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """GS_PMS_SECURE_COOKIES=1 (set on the real deployment, see auth.py) -
    SameSite=None + Secure, required for the cookie to survive a genuinely
    cross-site fetch (Vercel frontend -> Render backend). Without this, a
    real deploy's login "succeeds" (response body comes back fine) but the
    cookie silently never gets stored/sent - exactly what broke on the
    first real deploy, before this flag existed."""
    monkeypatch.setattr(
        auth_router, "_COOKIE_KWARGS", {"httponly": True, "samesite": "none", "secure": True}
    )

    response = anon_client.post(
        "/auth/login", json={"username": "admin", "password": "test-admin-password"}
    )
    set_cookie = response.headers.get("set-cookie", "").lower()
    assert "samesite=none" in set_cookie
    assert "secure" in set_cookie


def test_successful_login_triggers_a_background_sync(anon_client: TestClient):
    """The fallback for a host that sleeps when idle - see
    run_all_syncs_if_stale. No prior SyncRun exists in a fresh seeded DB, so
    login should trigger one."""
    anon_client.post("/auth/login", json={"username": "admin", "password": "test-admin-password"})

    runs = anon_client.get("/sync-runs").json()
    assert any(r["job_type"] == "KAMM_GMAIL" for r in runs)


def test_failed_login_does_not_trigger_a_background_sync(anon_client: TestClient):
    anon_client.post("/auth/login", json={"username": "admin", "password": "wrong-password"})

    with scheduler.new_session() as session:
        assert session.execute(select(SyncRun)).first() is None
