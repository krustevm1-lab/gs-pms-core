import os

os.environ.setdefault("GS_PMS_DATABASE_URL", "sqlite:///./.test_gs_pms.db")
os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("SESSION_SECRET", "test-secret-not-for-production")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from gs_pms.api.deps import get_session
from gs_pms.app import app
from gs_pms.db import init_db, make_session_factory
from gs_pms.seed import seed_portfolio


@pytest.fixture()
def anon_client():
    """A client that has NOT logged in - for testing the auth gate itself."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    init_db(engine)
    factory = make_session_factory(engine)

    with factory() as session:
        seed_portfolio(session)
        session.commit()

    def override_get_session():
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session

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
    response = anon_client.post("/auth/login", json={"password": "not-the-password"})

    assert response.status_code == 200
    assert response.json()["authenticated"] is False

    protected = anon_client.get("/apartments")
    assert protected.status_code == 401


def test_correct_password_authenticates_and_unlocks_protected_routes(anon_client: TestClient):
    login_response = anon_client.post("/auth/login", json={"password": "test-password"})

    assert login_response.json()["authenticated"] is True

    protected = anon_client.get("/apartments")
    assert protected.status_code == 200


def test_session_endpoint_reflects_login_state(anon_client: TestClient):
    before = anon_client.get("/auth/session")
    assert before.json()["authenticated"] is False

    anon_client.post("/auth/login", json={"password": "test-password"})

    after = anon_client.get("/auth/session")
    assert after.json()["authenticated"] is True


def test_logout_revokes_access(anon_client: TestClient):
    anon_client.post("/auth/login", json={"password": "test-password"})
    assert anon_client.get("/apartments").status_code == 200

    anon_client.post("/auth/logout")

    assert anon_client.get("/apartments").status_code == 401
