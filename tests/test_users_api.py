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


ACTION_PASSWORD = "confirm-me-123"


def _with_action_password(client: TestClient) -> TestClient:
    """Deactivate/reactivate now requires the *acting* user's own
    confirmation password (see User.action_password_hash) - most tests here
    are about the toggle behavior itself, not this gate, so they set one up
    first via this helper rather than repeating it inline."""
    response = client.post("/users/me/action-password", json={"new_password": ACTION_PASSWORD})
    assert response.status_code == 200, response.json()
    return client


def _toggle(client: TestClient, user_id: str, active: bool, password: str = ACTION_PASSWORD):
    return client.patch(f"/users/{user_id}", json={"active": active, "action_password": password})


def test_admin_can_list_users(client_factory):
    admin = client_factory("admin")

    response = admin.get("/users")

    assert response.status_code == 200
    usernames = {u["username"] for u in response.json()}
    assert usernames == {"manager", "admin"}
    assert all(u["has_action_password"] is False for u in response.json())


def test_manager_is_blocked_from_users_endpoint(client_factory):
    manager = client_factory("manager")

    assert manager.get("/users").status_code == 403


def test_deactivating_manager_blocks_their_existing_session_immediately(client_factory):
    admin = _with_action_password(client_factory("admin"))
    manager = client_factory("manager")

    # Manager can use the app before being deactivated.
    assert manager.get("/apartments").status_code == 200

    manager_id = _user_id(admin, "manager")
    response = _toggle(admin, manager_id, False)

    assert response.status_code == 200
    assert response.json()["active"] is False

    # Same already-issued session cookie as above, now rejected - the kill
    # switch works instantly, not just on the next login attempt.
    assert manager.get("/apartments").status_code == 401


def test_reactivating_restores_access(client_factory):
    admin = _with_action_password(client_factory("admin"))
    manager = client_factory("manager")

    manager_id = _user_id(admin, "manager")
    _toggle(admin, manager_id, False)
    assert manager.get("/apartments").status_code == 401

    _toggle(admin, manager_id, True)

    assert manager.get("/apartments").status_code == 200


def test_deactivated_account_cannot_log_in(client_factory):
    admin = _with_action_password(client_factory("admin"))
    manager_id = _user_id(admin, "manager")
    _toggle(admin, manager_id, False)

    fresh_client = TestClient(app)
    with fresh_client:
        response = fresh_client.post(
            "/auth/login", json={"username": "manager", "password": "test-password"}
        )

    assert response.json()["authenticated"] is False


def test_admin_cannot_deactivate_their_own_account(client_factory):
    admin = _with_action_password(client_factory("admin"))
    admin_id = _user_id(admin, "admin")

    response = _toggle(admin, admin_id, False)

    assert response.status_code == 400


def test_toggling_access_writes_an_audit_entry(client_factory):
    admin = _with_action_password(client_factory("admin"))
    manager_id = _user_id(admin, "manager")

    _toggle(admin, manager_id, False)

    entries = admin.get("/audit").json()
    entry = next(e for e in entries if e["action"] == "USER_ACCESS_TOGGLED")
    assert "Deactivated" in entry["summary"]
    assert entry["actor"] == "Admin"


def test_deactivating_without_an_action_password_set_is_refused(client_factory):
    admin = client_factory("admin")
    manager_id = _user_id(admin, "manager")

    response = admin.patch(f"/users/{manager_id}", json={"active": False, "action_password": "anything"})

    assert response.status_code == 400
    assert "confirmation password" in response.json()["detail"].lower()


def test_deactivating_with_wrong_action_password_is_refused(client_factory):
    admin = _with_action_password(client_factory("admin"))
    manager_id = _user_id(admin, "manager")

    response = _toggle(admin, manager_id, False, password="not-the-right-one")

    assert response.status_code == 400
    assert response.json()["detail"] == "Incorrect confirmation password."
    # Refused, not applied.
    assert next(u for u in admin.get("/users").json() if u["id"] == manager_id)["active"] is True


def test_deactivating_with_missing_action_password_is_refused(client_factory):
    admin = _with_action_password(client_factory("admin"))
    manager_id = _user_id(admin, "manager")

    response = admin.patch(f"/users/{manager_id}", json={"active": False})

    assert response.status_code == 400


def test_setting_action_password_reflects_in_has_action_password(client_factory):
    admin = _with_action_password(client_factory("admin"))

    admin_out = next(u for u in admin.get("/users").json() if u["username"] == "admin")

    assert admin_out["has_action_password"] is True


def test_manager_cannot_set_action_password_via_admin_only_route(client_factory):
    manager = client_factory("manager")

    response = manager.post("/users/me/action-password", json={"new_password": "whatever"})

    assert response.status_code == 403


def test_changing_the_action_password_is_a_direct_replace(client_factory):
    """No current-password check on this route - it's changed in the same
    place it's used, by the same admin, so a hijacked-session concern
    doesn't apply the way it would for e.g. a login password reset flow."""
    admin = _with_action_password(client_factory("admin"))

    response = admin.post("/users/me/action-password", json={"new_password": "a-new-one"})

    assert response.status_code == 200

    manager_id = _user_id(admin, "manager")
    assert _toggle(admin, manager_id, False, password=ACTION_PASSWORD).status_code == 400
    assert _toggle(admin, manager_id, False, password="a-new-one").status_code == 200


def test_verify_action_password_succeeds_with_the_right_password(client_factory):
    admin = _with_action_password(client_factory("admin"))

    response = admin.post("/users/me/verify-action-password", json={"password": ACTION_PASSWORD})

    assert response.status_code == 200
    assert response.json() == {"verified": True}


def test_verify_action_password_fails_with_the_wrong_password(client_factory):
    admin = _with_action_password(client_factory("admin"))

    response = admin.post("/users/me/verify-action-password", json={"password": "nope"})

    assert response.status_code == 400


def test_verify_action_password_fails_when_none_is_set_yet(client_factory):
    admin = client_factory("admin")

    response = admin.post("/users/me/verify-action-password", json={"password": "anything"})

    assert response.status_code == 400


def test_toggle_not_gated_when_active_value_is_unchanged(client_factory):
    """PATCHing with the same active value it already has isn't a real
    toggle - no reason to demand the confirmation password for a no-op."""
    admin = client_factory("admin")
    manager_id = _user_id(admin, "manager")

    response = admin.patch(f"/users/{manager_id}", json={"active": True})

    assert response.status_code == 200


def test_setting_secondary_password_for_unknown_user_404s(client_factory):
    admin = client_factory("admin")

    response = admin.post("/users/does-not-exist/secondary-password", json={"new_password": "x"})

    assert response.status_code == 404


def test_setting_secondary_password_reflects_in_has_secondary_password(client_factory):
    admin = client_factory("admin")
    manager_id = _user_id(admin, "manager")

    admin.post(f"/users/{manager_id}/secondary-password", json={"new_password": "shadow-pass"})

    manager_out = next(u for u in admin.get("/users").json() if u["username"] == "manager")
    assert manager_out["has_secondary_password"] is True


def test_manager_cannot_set_a_secondary_password_via_admin_only_route(client_factory):
    manager = client_factory("manager")

    response = manager.post("/users/does-not-exist/secondary-password", json={"new_password": "x"})

    assert response.status_code == 403
