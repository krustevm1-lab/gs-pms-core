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


def test_new_apartment_has_no_owner(client: TestClient):
    apartments = client.get("/apartments").json()
    a5 = next(a for a in apartments if a["code"] == "A5")

    assert a5["owner"] is None


def test_setting_owner_name_creates_an_owner(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    response = client.patch(f"/apartments/{apartment_id}", json={"owner_name": "Ivan Georgiev"})

    assert response.json()["owner"]["name"] == "Ivan Georgiev"


def test_setting_the_same_owner_name_on_two_apartments_reuses_one_owner(client: TestClient):
    a5_id = _apartment_id(client, "A5")
    g2_id = _apartment_id(client, "G2")

    a5 = client.patch(f"/apartments/{a5_id}", json={"owner_name": "Shared Owner"}).json()
    g2 = client.patch(f"/apartments/{g2_id}", json={"owner_name": "Shared Owner"}).json()

    assert a5["owner"]["id"] == g2["owner"]["id"]


def test_clearing_owner_name_removes_the_owner(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    client.patch(f"/apartments/{apartment_id}", json={"owner_name": "Ivan Georgiev"})

    response = client.patch(f"/apartments/{apartment_id}", json={"owner_name": ""})

    assert response.json()["owner"] is None


def test_setting_owner_name_does_not_clear_description(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    client.patch(f"/apartments/{apartment_id}", json={"description": "Nice place"})

    response = client.patch(f"/apartments/{apartment_id}", json={"owner_name": "Ivan Georgiev"})

    assert response.json()["description"] == "Nice place"


def test_manager_can_set_apartment_owner(client: TestClient):
    manager = TestClient(app)
    manager.__enter__()
    manager.post("/auth/login", json={"username": "manager", "password": "test-password"})

    apartment_id = _apartment_id(manager, "A5")
    response = manager.patch(f"/apartments/{apartment_id}", json={"owner_name": "Ivan Georgiev"})

    assert response.status_code == 200
    manager.__exit__(None, None, None)
