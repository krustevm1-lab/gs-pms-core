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
from gs_pms.domain.models import SharedInventoryGroup
from gs_pms.seed import seed_portfolio, seed_users

ICS_ONE_EVENT = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//EN
BEGIN:VEVENT
UID:evt-feed-1
DTSTART;VALUE=DATE:20260910
DTEND;VALUE=DATE:20260915
SUMMARY:Reserved
END:VEVENT
END:VCALENDAR
"""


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


# --- Channel listings ---


def test_create_and_list_channel_listing(client: TestClient):
    apartment_id = _apartment_id(client, "A5")

    create_response = client.post(
        "/channel-listings",
        json={"apartment_id": apartment_id, "channel": "BOOKING", "feed_url": "https://example.invalid/a5.ics"},
    )

    assert create_response.status_code == 201
    body = create_response.json()
    assert body["apartment_code"] == "A5"
    assert body["active"] is True

    listed = client.get("/channel-listings").json()
    assert len(listed) == 1


def test_update_channel_listing_feed_url(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    created = client.post(
        "/channel-listings", json={"apartment_id": apartment_id, "channel": "BOOKING"}
    ).json()

    response = client.patch(
        f"/channel-listings/{created['id']}",
        json={"feed_url": "https://example.invalid/updated.ics", "active": False},
    )

    assert response.status_code == 200
    assert response.json()["feed_url"] == "https://example.invalid/updated.ics"
    assert response.json()["active"] is False


def test_sync_channel_listing_without_feed_url_fails(client: TestClient):
    apartment_id = _apartment_id(client, "A5")
    created = client.post(
        "/channel-listings", json={"apartment_id": apartment_id, "channel": "BOOKING"}
    ).json()

    response = client.post(f"/channel-listings/{created['id']}/sync")

    assert response.status_code == 400


def test_sync_channel_listing_fetches_and_syncs(client: TestClient, monkeypatch):
    import gs_pms.api.routers.channel_listings as router_module

    monkeypatch.setattr(router_module, "fetch_ical_feed", lambda url, **kw: ICS_ONE_EVENT)

    apartment_id = _apartment_id(client, "A5")
    created = client.post(
        "/channel-listings",
        json={"apartment_id": apartment_id, "channel": "BOOKING", "feed_url": "https://example.invalid/a5.ics"},
    ).json()

    response = client.post(f"/channel-listings/{created['id']}/sync")

    assert response.status_code == 200
    assert response.json()["created"] == 1

    reservations = client.get("/reservations", params={"apartment_id": apartment_id}).json()
    assert len(reservations) == 1
    assert reservations[0]["external_reservation_id"] == "evt-feed-1"


def test_sync_channel_listing_fetch_failure_returns_502(client: TestClient, monkeypatch):
    import gs_pms.api.routers.channel_listings as router_module
    from gs_pms.importers.ical import IcalFetchError

    def raise_fetch_error(url, **kw):
        raise IcalFetchError("boom")

    monkeypatch.setattr(router_module, "fetch_ical_feed", raise_fetch_error)

    apartment_id = _apartment_id(client, "A5")
    created = client.post(
        "/channel-listings",
        json={"apartment_id": apartment_id, "channel": "BOOKING", "feed_url": "https://example.invalid/a5.ics"},
    ).json()

    response = client.post(f"/channel-listings/{created['id']}/sync")

    assert response.status_code == 502


def test_channel_listings_require_auth(client: TestClient):
    client.post("/auth/logout")

    response = client.get("/channel-listings")

    assert response.status_code == 401


# --- Shared groups ---


def test_list_shared_groups_returns_seeded_g2_g6(client: TestClient):
    response = client.get("/shared-groups")

    assert response.status_code == 200
    groups = response.json()
    assert len(groups) == 1
    assert groups[0]["code"] == "AIRBNB-G2-G6"
    assert set(groups[0]["apartment_codes"]) == {"G2", "G6"}
    assert groups[0]["feed_url"] is None


def test_update_shared_group_feed_url(client: TestClient, monkeypatch):
    override = app.dependency_overrides[get_session]
    session = next(override())
    group = session.execute(
        select(SharedInventoryGroup).where(SharedInventoryGroup.code == "AIRBNB-G2-G6")
    ).scalar_one()

    response = client.patch(
        f"/shared-groups/{group.id}", json={"feed_url": "https://example.invalid/shared.ics"}
    )

    assert response.status_code == 200
    assert response.json()["feed_url"] == "https://example.invalid/shared.ics"


def test_sync_shared_group_fetches_and_creates_queue_item(client: TestClient, monkeypatch):
    import gs_pms.api.routers.shared_groups as router_module

    monkeypatch.setattr(router_module, "fetch_ical_feed", lambda url, **kw: ICS_ONE_EVENT)

    override = app.dependency_overrides[get_session]
    session = next(override())
    group = session.execute(
        select(SharedInventoryGroup).where(SharedInventoryGroup.code == "AIRBNB-G2-G6")
    ).scalar_one()
    group.feed_url = "https://example.invalid/shared.ics"
    session.commit()

    response = client.post(f"/shared-groups/{group.id}/sync")

    assert response.status_code == 200
    assert response.json()["created"] == 1

    queue = client.get("/shared-queue").json()
    assert len(queue) == 1
    assert queue[0]["decision"] == "REVIEW"
