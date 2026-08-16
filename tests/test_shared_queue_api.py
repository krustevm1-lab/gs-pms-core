import datetime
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
from gs_pms.availability import create_reservation
from gs_pms.db import init_db, make_session_factory
from gs_pms.domain.enums import Channel
from gs_pms.domain.models import Apartment, SharedInventoryGroup, SharedQueueItem
from gs_pms.seed import seed_portfolio, seed_users

CHECK_IN = datetime.date(2026, 9, 10)
CHECK_OUT = datetime.date(2026, 9, 15)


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


def _session():
    return next(app.dependency_overrides[get_session]())


def _seed_queue_item(external_event_id: str = "evt-1") -> str:
    session = _session()
    item = SharedQueueItem(
        shared_inventory_group_id=session.execute(
            select(SharedInventoryGroup).where(SharedInventoryGroup.code == "AIRBNB-G2-G6")
        ).scalar_one().id,
        external_event_id=external_event_id,
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
    )
    session.add(item)
    session.commit()
    return item.id


def test_list_shared_queue_both_free_is_review(client: TestClient):
    _seed_queue_item()

    response = client.get("/shared-queue")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["decision"] == "REVIEW"
    codes = {o["apartment_code"] for o in items[0]["apartment_options"]}
    assert codes == {"G2", "G6"}


def test_resolve_review_without_apartment_id_fails(client: TestClient):
    item_id = _seed_queue_item()

    response = client.post(f"/shared-queue/{item_id}/resolve", json={})

    assert response.status_code == 400


def test_resolve_review_with_apartment_id_succeeds(client: TestClient):
    item_id = _seed_queue_item()
    session = _session()
    g2_id = session.execute(select(Apartment).where(Apartment.code == "G2")).scalar_one().id

    response = client.post(f"/shared-queue/{item_id}/resolve", json={"apartment_id": g2_id})

    assert response.status_code == 200
    body = response.json()
    assert body["apartment_code"] == "G2"
    assert body["decision"] == "REVIEW"

    # Resolved items drop out of the pending list.
    assert client.get("/shared-queue").json() == []


def test_resolve_auto_assign_needs_no_apartment_id(client: TestClient):
    session = _session()
    g6 = session.execute(select(Apartment).where(Apartment.code == "G6")).scalar_one()
    create_reservation(
        session, apartment_id=g6.id, channel=Channel.DIRECT, check_in=CHECK_IN, check_out=CHECK_OUT
    )
    session.commit()

    item_id = _seed_queue_item()

    response = client.post(f"/shared-queue/{item_id}/resolve", json={})

    assert response.status_code == 200
    assert response.json()["apartment_code"] == "G2"
    assert response.json()["decision"] == "AUTO_ASSIGN"


def test_resolve_conflict_is_blocked(client: TestClient):
    session = _session()
    for code in ("G2", "G6"):
        apartment = session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()
        create_reservation(
            session,
            apartment_id=apartment.id,
            channel=Channel.DIRECT,
            check_in=CHECK_IN,
            check_out=CHECK_OUT,
        )
    session.commit()

    item_id = _seed_queue_item()

    response = client.post(f"/shared-queue/{item_id}/resolve", json={})

    assert response.status_code == 400


def test_resolving_writes_an_audit_entry(client: TestClient):
    item_id = _seed_queue_item()
    session = _session()
    g2_id = session.execute(select(Apartment).where(Apartment.code == "G2")).scalar_one().id

    client.post(f"/shared-queue/{item_id}/resolve", json={"apartment_id": g2_id})

    entries = client.get("/audit").json()
    entry = next(e for e in entries if e["action"] == "SHARED_ASSIGNMENT_RESOLVED")
    assert "G2" in entry["summary"]


def test_shared_queue_requires_auth(client: TestClient):
    client.post("/auth/logout")

    response = client.get("/shared-queue")

    assert response.status_code == 401
