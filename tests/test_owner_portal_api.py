import os

os.environ.setdefault("GS_PMS_DATABASE_URL", "sqlite:///./.test_gs_pms.db")
os.environ.setdefault("MANAGER_PASSWORD", "test-password")
os.environ.setdefault("ADMIN_PASSWORD", "test-password")
os.environ.setdefault("SESSION_SECRET", "test-secret-not-for-production")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from gs_pms.api.deps import get_session
from gs_pms.app import app
from gs_pms.db import init_db, make_session_factory
from gs_pms.domain.models import Apartment, Owner
from gs_pms.seed import seed_portfolio, seed_users


@pytest.fixture()
def env():
    """Same shared-in-memory-db, multi-client pattern as test_users_api.py -
    a staff `admin` client for setup, plus a factory for fresh anonymous
    clients (owner login has its own cookie, never the staff session)."""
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

    def new_client() -> TestClient:
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c

    admin = new_client()
    admin.post("/auth/login", json={"username": "admin", "password": "test-password"})

    yield admin, new_client, factory

    for c in clients:
        c.__exit__(None, None, None)
    app.dependency_overrides.clear()


def _owner_id(admin: TestClient, name: str) -> str:
    owners = admin.get("/owner-accounts").json()
    match = next((o for o in owners if o["name"] == name), None)
    if match is not None:
        return match["id"]
    # get_or_create via the apartments PATCH, matching how owners are
    # actually created in this app (typed on an apartment, not a
    # dedicated "create owner" form).
    apartment_id = admin.get("/apartments").json()[0]["id"]
    admin.patch(f"/apartments/{apartment_id}", json={"owner_name": name})
    owners = admin.get("/owner-accounts").json()
    return next(o for o in owners if o["name"] == name)["id"]


def test_admin_can_create_an_owner_login_and_the_owner_can_log_in(env):
    admin, new_client, _ = env
    owner_id = _owner_id(admin, "Ivan Georgiev")

    response = admin.post(
        f"/owner-accounts/{owner_id}/set-credentials",
        json={"username": "ivan", "password": "owner-pass-123"},
    )
    assert response.status_code == 200
    assert response.json()["has_account"] is True

    owner_client = new_client()
    login = owner_client.post("/owner/login", json={"username": "ivan", "password": "owner-pass-123"})

    assert login.json()["authenticated"] is True
    assert login.json()["owner"]["name"] == "Ivan Georgiev"


def test_wrong_password_fails_owner_login(env):
    admin, new_client, _ = env
    owner_id = _owner_id(admin, "Ivan Georgiev")
    admin.post(f"/owner-accounts/{owner_id}/set-credentials", json={"username": "ivan", "password": "correct"})

    owner_client = new_client()
    login = owner_client.post("/owner/login", json={"username": "ivan", "password": "wrong"})

    assert login.json()["authenticated"] is False


def test_owner_without_an_account_cannot_log_in(env):
    admin, new_client, _ = env
    _owner_id(admin, "No Login Owner")

    owner_client = new_client()
    login = owner_client.post("/owner/login", json={"username": "whatever", "password": "whatever"})

    assert login.json()["authenticated"] is False


def test_duplicate_username_across_owners_is_rejected(env):
    admin, new_client, _ = env
    owner_a = _owner_id(admin, "Owner A")
    owner_b = _owner_id(admin, "Owner B")
    admin.post(f"/owner-accounts/{owner_a}/set-credentials", json={"username": "shared", "password": "x"})

    response = admin.post(f"/owner-accounts/{owner_b}/set-credentials", json={"username": "shared", "password": "y"})

    assert response.status_code == 409


def test_owner_ledger_requires_owner_session_not_staff_session(env):
    admin, new_client, _ = env

    # The staff session is a completely different cookie/system - an admin
    # who's logged into the internal app must not get access to the owner
    # portal's endpoint just by being authenticated at all.
    response = admin.get("/owner/ledger")

    assert response.status_code == 401


def test_owner_ledger_requires_no_session_at_all_returns_401():
    anon = TestClient(app)
    with anon:
        response = anon.get("/owner/ledger")

    assert response.status_code == 401


def test_owner_ledger_is_scoped_to_only_their_own_apartments(env):
    admin, new_client, factory = env

    apartments = admin.get("/apartments").json()
    a5_id = next(a["id"] for a in apartments if a["code"] == "A5")
    a2_id = next(a["id"] for a in apartments if a["code"] == "A2")
    admin.patch(f"/apartments/{a5_id}", json={"owner_name": "Owner A"})
    admin.patch(f"/apartments/{a2_id}", json={"owner_name": "Owner B"})

    owner_a_id = _owner_id(admin, "Owner A")
    admin.post(f"/owner-accounts/{owner_a_id}/set-credentials", json={"username": "ownera", "password": "pw"})

    owner_client = new_client()
    owner_client.post("/owner/login", json={"username": "ownera", "password": "pw"})

    ledger = owner_client.get("/owner/ledger").json()
    codes = {g["apartment_code"] for g in ledger}

    assert codes == {"A5"}


def test_deactivating_an_owner_blocks_their_existing_session_immediately(env):
    admin, new_client, _ = env
    owner_id = _owner_id(admin, "Ivan Georgiev")
    admin.post(f"/owner-accounts/{owner_id}/set-credentials", json={"username": "ivan", "password": "pw"})

    owner_client = new_client()
    owner_client.post("/owner/login", json={"username": "ivan", "password": "pw"})
    assert owner_client.get("/owner/ledger").status_code == 200

    admin.patch(f"/owner-accounts/{owner_id}", json={"active": False})

    assert owner_client.get("/owner/ledger").status_code == 401


def test_owner_accounts_endpoints_require_admin_not_just_manager(env):
    admin, new_client, _ = env
    manager = new_client()
    manager.post("/auth/login", json={"username": "manager", "password": "test-password"})

    assert manager.get("/owner-accounts").status_code == 403


def test_owner_accounts_endpoints_require_auth():
    anon = TestClient(app)
    with anon:
        response = anon.get("/owner-accounts")

    assert response.status_code == 401


def test_setting_credentials_writes_an_audit_entry(env):
    admin, new_client, _ = env
    owner_id = _owner_id(admin, "Ivan Georgiev")

    admin.post(f"/owner-accounts/{owner_id}/set-credentials", json={"username": "ivan", "password": "pw"})

    entries = admin.get("/audit").json()
    entry = next(e for e in entries if e["entity_type"] == "Owner" and "portal login" in e["summary"])
    assert "Created" in entry["summary"]
    assert entry["actor"] == "Admin"


def test_list_owner_accounts_reports_apartment_count(env):
    admin, new_client, _ = env
    apartments = admin.get("/apartments").json()
    a5_id = next(a["id"] for a in apartments if a["code"] == "A5")
    admin.patch(f"/apartments/{a5_id}", json={"owner_name": "Counted Owner"})

    accounts = admin.get("/owner-accounts").json()
    match = next(a for a in accounts if a["name"] == "Counted Owner")

    assert match["apartment_count"] == 1


def test_deleting_an_unused_owner_succeeds(env):
    admin, new_client, _ = env
    owner_id = _owner_id(admin, "Unused Owner")
    # _owner_id assigns the owner to an apartment to create it - clear that
    # link again so the owner row is genuinely orphaned, matching the real
    # "leftover typo'd duplicate" scenario this endpoint exists for.
    apartments = admin.get("/apartments").json()
    linked = next(a for a in apartments if a.get("owner") and a["owner"]["id"] == owner_id)
    admin.patch(f"/apartments/{linked['id']}", json={"owner_name": ""})

    response = admin.delete(f"/owner-accounts/{owner_id}")

    assert response.status_code == 204
    accounts = admin.get("/owner-accounts").json()
    assert not any(a["id"] == owner_id for a in accounts)


def test_deleting_an_owner_with_apartments_is_refused(env):
    admin, new_client, _ = env
    apartments = admin.get("/apartments").json()
    a5_id = next(a["id"] for a in apartments if a["code"] == "A5")
    admin.patch(f"/apartments/{a5_id}", json={"owner_name": "In Use Owner"})
    owner_id = _owner_id(admin, "In Use Owner")

    response = admin.delete(f"/owner-accounts/{owner_id}")

    assert response.status_code == 409
    accounts = admin.get("/owner-accounts").json()
    assert any(a["id"] == owner_id for a in accounts)


def test_deleting_unknown_owner_404s(env):
    admin, new_client, _ = env

    response = admin.delete("/owner-accounts/does-not-exist")

    assert response.status_code == 404


def test_deleting_owner_requires_admin(env):
    admin, new_client, _ = env
    owner_id = _owner_id(admin, "Some Owner")
    manager = new_client()
    manager.post("/auth/login", json={"username": "manager", "password": "test-password"})

    response = manager.delete(f"/owner-accounts/{owner_id}")

    assert response.status_code == 403
