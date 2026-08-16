import datetime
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
from gs_pms.api.routers import gmail_sync
from gs_pms.app import app
from gs_pms.db import init_db, make_session_factory
from gs_pms.gmail_client import GmailMessage, GmailNotAuthorizedError
from gs_pms.seed import seed_portfolio, seed_users
from tests.test_airbnb_email_parser import REAL_BODY, REAL_SUBJECT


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


def test_sync_returns_400_when_gmail_not_authorized(client: TestClient, monkeypatch):
    def _raise():
        raise GmailNotAuthorizedError("No token found.")

    monkeypatch.setattr(gmail_sync, "get_gmail_service", _raise)

    response = client.post("/gmail/sync-kamm-notifications")

    assert response.status_code == 400


def test_sync_airbnb_confirmations_enriches_and_reports_counts(client: TestClient, monkeypatch):
    monkeypatch.setattr(gmail_sync, "get_gmail_service", lambda: object())
    monkeypatch.setattr(
        gmail_sync,
        "fetch_messages",
        lambda service, query, **kwargs: [
            GmailMessage(
                subject=REAL_SUBJECT,
                body=REAL_BODY,
                received_at=datetime.datetime(2026, 8, 10, 9, 0, tzinfo=datetime.timezone.utc),
            )
        ],
    )

    response = client.post("/gmail/sync-airbnb-confirmations")

    assert response.status_code == 200
    body = response.json()
    assert body["messages_seen"] == 1
    # No existing reservation for these dates in a fresh seeded DB, so it's queued, not enriched.
    assert body["queued_for_review"] == 1
    assert body["enriched"] == 0

    unmatched = client.get("/kamm/unmatched").json()
    assert len(unmatched) == 1
    assert unmatched[0]["channel"] == "AIRBNB"
    assert unmatched[0]["guest_name"] == "Mario Neaca"
    assert unmatched[0]["price"] == "612.00"


def test_sync_kamm_notifications_queues_item(client: TestClient, monkeypatch):
    monkeypatch.setattr(gmail_sync, "get_gmail_service", lambda: object())

    email = (
        "Booking.com - Нова резервация! (6381039999, петък, 14 август 2026 г.)\n"
        "Booking confirmation — 6381039999\n"
        "https://admin.booking.com/hotel/hoteladmin/extranet_ng/manage/booking.html"
        "?res_id=6381039999&hotel_id=13885890"
    )
    monkeypatch.setattr(
        gmail_sync,
        "fetch_messages",
        lambda service, query, **kwargs: [
            GmailMessage(
                subject="Нова резервация",
                body=email,
                received_at=datetime.datetime(2026, 8, 14, 9, 0, tzinfo=datetime.timezone.utc),
            )
        ],
    )

    response = client.post("/gmail/sync-kamm-notifications")

    assert response.status_code == 200
    body = response.json()
    assert body["messages_seen"] == 1
    assert body["queued_for_review"] == 1

    unmatched = client.get("/kamm/unmatched").json()
    assert len(unmatched) == 1
    assert unmatched[0]["channel"] == "BOOKING"
