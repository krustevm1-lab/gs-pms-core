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


def test_owner_ledger_requires_login():
    anon = TestClient(app)
    response = anon.get("/owner-ledger")
    assert response.status_code == 401


def test_owner_ledger_computes_the_split_end_to_end(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    client.patch(f"/apartments/{apartment_id}", json={"owner_name": "Ivan Georgiev"})

    reservation = client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "BOOKING",
            "check_in": "2026-09-01",
            "check_out": "2026-09-04",
            "price": 300,
            "commission": 50,
        },
    ).json()
    client.patch(f"/reservations/{reservation['id']}", json={"breakfast": 20})

    response = client.get("/owner-ledger")

    assert response.status_code == 200
    groups = response.json()
    group = next(g for g in groups if g["owner_name"] == "Ivan Georgiev")
    row = group["rows"][0]
    assert row["apartment_code"] == "A5"
    assert row["nights"] == 3
    assert row["breakfast"] == "20.00"
    assert row["neto"] == "250.00"
    assert row["owner_share"] == "150.00"
    assert row["manager_share"] == "100.00"


def test_manager_can_read_the_owner_ledger(client: TestClient):
    manager = TestClient(app)
    manager.__enter__()
    manager.post("/auth/login", json={"username": "manager", "password": "test-password"})

    response = manager.get("/owner-ledger")

    assert response.status_code == 200
    manager.__exit__(None, None, None)


def test_owner_ledger_date_filter(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    client.patch(f"/apartments/{apartment_id}", json={"owner_name": "Ivan Georgiev"})
    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "BOOKING",
            "check_in": "2026-08-01",
            "check_out": "2026-08-04",
            "price": 100,
        },
    )
    client.post(
        "/reservations",
        json={
            "apartment_id": apartment_id,
            "channel": "AIRBNB",
            "check_in": "2026-09-10",
            "check_out": "2026-09-12",
            "price": 100,
        },
    )

    response = client.get("/owner-ledger?from_date=2026-09-01&to_date=2026-09-30")

    group = next(g for g in response.json() if g["owner_name"] == "Ivan Georgiev")
    assert len(group["rows"]) == 1
    assert group["rows"][0]["check_in"] == "2026-09-10"
