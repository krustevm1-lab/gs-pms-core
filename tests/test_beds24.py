import os
from datetime import date as date_type

os.environ.setdefault("GS_PMS_DATABASE_URL", "sqlite:///./.test_gs_pms.db")
os.environ.setdefault("MANAGER_PASSWORD", "test-password")
os.environ.setdefault("ADMIN_PASSWORD", "test-password")
os.environ.setdefault("SESSION_SECRET", "test-secret-not-for-production")
os.environ["BEDS24_WEBHOOK_SECRET"] = "test-webhook-secret"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from gs_pms.api.deps import get_session
from gs_pms.app import app
from gs_pms.channel_manager.base import NormalizedBookingEvent, UnmappedBookingEvent
from gs_pms.channel_manager.beds24 import parse_booking_webhook
from gs_pms.db import init_db, make_session_factory
from gs_pms.domain.enums import Channel, ImportItemStatus, ReservationStatus
from gs_pms.domain.models import Apartment, Beds24RoomMapping, Reservation, UnmatchedImportItem
from gs_pms.importers.beds24_import import Beds24WebhookOutcome, apply_beds24_event
from gs_pms.seed import seed_portfolio, seed_users


def _booking_webhook_payload(**overrides) -> dict:
    booking = {
        "id": 999001,
        "propertyId": 349240,
        "roomId": 720636,
        "unitId": None,
        "status": "confirmed",
        "channel": "booking",
        "arrival": "2026-11-05",
        "departure": "2026-11-08",
        "firstName": "Jane",
        "lastName": "Doe",
        "price": 250.50,
        "commission": 37.58,
    }
    booking.update(overrides)
    return {"timeStamp": "2026-08-24T10:00:00Z", "booking": booking}


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(engine)
    factory = make_session_factory(engine)

    with factory() as session:
        seed_portfolio(session)
        session.commit()

    with factory() as session:
        yield session


def _g14_apartment_id(session: Session) -> str:
    apartment = session.execute(select(Apartment).where(Apartment.code == "G14")).scalar_one()
    return apartment.id


def test_parse_webhook_maps_to_apartment_via_mapping_table(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    db_session.commit()

    event = parse_booking_webhook(db_session, _booking_webhook_payload())

    assert isinstance(event, NormalizedBookingEvent)
    assert event.apartment_id == apartment_id
    assert event.channel == Channel.BOOKING
    assert event.external_reservation_id == "beds24-999001"
    assert event.guest_name == "Jane Doe"
    assert str(event.check_in) == "2026-11-05"
    assert str(event.check_out) == "2026-11-08"
    assert event.cancelled is False


def test_parse_webhook_unmapped_room_queues_for_review(db_session: Session):
    event = parse_booking_webhook(db_session, _booking_webhook_payload())

    assert isinstance(event, UnmappedBookingEvent)
    assert event.channel == Channel.BOOKING
    assert event.guest_name == "Jane Doe"
    assert "No Beds24RoomMapping" in event.reason


def test_parse_webhook_unrecognized_channel_has_no_channel(db_session: Session):
    event = parse_booking_webhook(db_session, _booking_webhook_payload(channel="expedia"))

    assert isinstance(event, UnmappedBookingEvent)
    assert event.channel is None


def test_parse_webhook_detects_cancellation(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    db_session.commit()

    event = parse_booking_webhook(db_session, _booking_webhook_payload(status="cancelled"))

    assert isinstance(event, NormalizedBookingEvent)
    assert event.cancelled is True


def test_apply_normalized_event_creates_reservation(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    db_session.commit()

    event = parse_booking_webhook(db_session, _booking_webhook_payload())
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.APPLIED
    assert result.reservation is not None
    assert result.reservation.status == ReservationStatus.ACTIVE

    stored = db_session.get(Reservation, result.reservation.id)
    assert stored.apartment_id == apartment_id
    assert float(stored.price) == pytest.approx(250.50)


def test_apply_unmapped_event_creates_queue_item(db_session: Session):
    event = parse_booking_webhook(db_session, _booking_webhook_payload())
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.QUEUED_FOR_REVIEW
    assert result.queue_item is not None

    stored = db_session.get(UnmatchedImportItem, result.queue_item.id)
    assert stored.external_reservation_id == "beds24-999001"
    assert stored.guest_name == "Jane Doe"


def test_apply_enriches_existing_reservation_with_same_exact_dates(db_session: Session):
    """Same apartment, same exact dates, but a DIFFERENT external id (e.g. an
    older iCal-imported placeholder) - should enrich that reservation
    in-place, not report a conflict and not create a second row."""
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    placeholder = Reservation(
        apartment_id=apartment_id,
        channel=Channel.BOOKING,
        external_reservation_id="abc123@booking.com",
        check_in=date_type.fromisoformat("2026-11-05"),
        check_out=date_type.fromisoformat("2026-11-08"),
        status=ReservationStatus.ACTIVE,
    )
    db_session.add(placeholder)
    db_session.commit()

    event = parse_booking_webhook(db_session, _booking_webhook_payload())
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.APPLIED
    assert result.reservation.id == placeholder.id

    stored = db_session.get(Reservation, placeholder.id)
    assert stored.external_reservation_id == "abc123@booking.com"
    assert stored.channel == Channel.BOOKING
    assert stored.guest.full_name == "Jane Doe"
    assert float(stored.price) == pytest.approx(250.50)
    assert "Confirmed by Beds24" in (stored.notes or "")

    all_reservations = db_session.execute(
        select(Reservation).where(Reservation.apartment_id == apartment_id)
    ).scalars().all()
    assert len(all_reservations) == 1


def test_apply_enrichment_corrects_a_wrong_channel(db_session: Session):
    """Confirmed 2026-09-01 in production: an anonymous, nameless Airbnb
    iCal block (several apartments have Booking and Airbnb calendars synced
    together, so the same stay shows a block on both - see ical.py) existed
    for the same exact dates before Beds24 later confirmed the stay as
    channel=booking. Beds24 pulls from the OTA's own system and is
    authoritative about which channel actually sold it - the enriched
    reservation must end up BOOKING, not stuck on the placeholder's
    original AIRBNB tag."""
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    placeholder = Reservation(
        apartment_id=apartment_id,
        channel=Channel.AIRBNB,
        external_reservation_id="anon-airbnb-block@airbnb.com",
        check_in=date_type.fromisoformat("2026-11-05"),
        check_out=date_type.fromisoformat("2026-11-08"),
        status=ReservationStatus.ACTIVE,
    )
    db_session.add(placeholder)
    db_session.commit()

    event = parse_booking_webhook(db_session, _booking_webhook_payload())  # channel="booking" by default
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.APPLIED
    stored = db_session.get(Reservation, placeholder.id)
    assert stored.channel == Channel.BOOKING
    assert stored.external_reservation_id == "anon-airbnb-block@airbnb.com"
    assert stored.guest.full_name == "Jane Doe"


def _wide_placeholder(session: Session, apartment_id: str, check_in: str, check_out: str) -> Reservation:
    placeholder = Reservation(
        apartment_id=apartment_id,
        channel=Channel.BOOKING,
        external_reservation_id="wide-placeholder@booking.com",
        check_in=date_type.fromisoformat(check_in),
        check_out=date_type.fromisoformat(check_out),
        status=ReservationStatus.ACTIVE,
        notes="CLOSED - Not available",
    )
    session.add(placeholder)
    session.commit()
    return placeholder


def test_carve_out_from_middle_of_placeholder_leaves_two_remainders(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    placeholder = _wide_placeholder(db_session, apartment_id, "2026-11-01", "2026-11-10")

    event = parse_booking_webhook(db_session, _booking_webhook_payload())  # 2026-11-05 -> 2026-11-08
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.APPLIED
    assert result.reservation.external_reservation_id == "beds24-999001"
    assert str(result.reservation.check_in) == "2026-11-05"
    assert str(result.reservation.check_out) == "2026-11-08"

    all_reservations = db_session.execute(
        select(Reservation)
        .where(Reservation.apartment_id == apartment_id, Reservation.status == ReservationStatus.ACTIVE)
        .order_by(Reservation.check_in)
    ).scalars().all()
    assert len(all_reservations) == 3
    left, middle, right = all_reservations
    assert (str(left.check_in), str(left.check_out)) == ("2026-11-01", "2026-11-05")
    assert left.id == placeholder.id
    assert (str(middle.check_in), str(middle.check_out)) == ("2026-11-05", "2026-11-08")
    assert middle.id == result.reservation.id
    assert (str(right.check_in), str(right.check_out)) == ("2026-11-08", "2026-11-10")
    assert right.guest_id is None


def test_carve_out_from_left_edge_shrinks_placeholder(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    placeholder = _wide_placeholder(db_session, apartment_id, "2026-11-05", "2026-11-10")

    event = parse_booking_webhook(db_session, _booking_webhook_payload())  # 2026-11-05 -> 2026-11-08
    apply_beds24_event(db_session, event)
    db_session.commit()

    all_reservations = db_session.execute(
        select(Reservation)
        .where(Reservation.apartment_id == apartment_id, Reservation.status == ReservationStatus.ACTIVE)
        .order_by(Reservation.check_in)
    ).scalars().all()
    assert len(all_reservations) == 2
    assert (str(all_reservations[1].check_in), str(all_reservations[1].check_out)) == ("2026-11-08", "2026-11-10")
    assert all_reservations[1].id == placeholder.id


def test_carve_out_from_right_edge_shrinks_placeholder(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    placeholder = _wide_placeholder(db_session, apartment_id, "2026-11-01", "2026-11-08")

    event = parse_booking_webhook(db_session, _booking_webhook_payload())  # 2026-11-05 -> 2026-11-08
    apply_beds24_event(db_session, event)
    db_session.commit()

    all_reservations = db_session.execute(
        select(Reservation)
        .where(Reservation.apartment_id == apartment_id, Reservation.status == ReservationStatus.ACTIVE)
        .order_by(Reservation.check_in)
    ).scalars().all()
    assert len(all_reservations) == 2
    assert (str(all_reservations[0].check_in), str(all_reservations[0].check_out)) == ("2026-11-01", "2026-11-05")
    assert all_reservations[0].id == placeholder.id


def test_placeholder_with_assigned_guest_is_never_carved(db_session: Session):
    """A reservation with a real guest already isn't a coarse placeholder -
    even if its dates strictly contain the incoming booking, it must be
    left untouched and reported as a genuine conflict instead."""
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    from gs_pms.guests import get_or_create_guest

    guest = get_or_create_guest(db_session, "Someone Real")
    db_session.add(
        Reservation(
            apartment_id=apartment_id,
            channel=Channel.DIRECT,
            external_reservation_id=None,
            check_in=date_type.fromisoformat("2026-11-01"),
            check_out=date_type.fromisoformat("2026-11-10"),
            status=ReservationStatus.ACTIVE,
            guest_id=guest.id,
        )
    )
    db_session.commit()

    event = parse_booking_webhook(db_session, _booking_webhook_payload())  # 2026-11-05 -> 2026-11-08
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.CONFLICT

    all_reservations = db_session.execute(
        select(Reservation).where(Reservation.apartment_id == apartment_id)
    ).scalars().all()
    assert len(all_reservations) == 1


def test_ambiguous_multiple_containing_placeholders_falls_back_to_conflict(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    db_session.add(
        Reservation(
            apartment_id=apartment_id,
            channel=Channel.BOOKING,
            external_reservation_id="wide-1@booking.com",
            check_in=date_type.fromisoformat("2026-11-01"),
            check_out=date_type.fromisoformat("2026-11-10"),
            status=ReservationStatus.ACTIVE,
        )
    )
    db_session.add(
        Reservation(
            apartment_id=apartment_id,
            channel=Channel.AIRBNB,
            external_reservation_id="wide-2@airbnb.com",
            check_in=date_type.fromisoformat("2026-11-02"),
            check_out=date_type.fromisoformat("2026-11-09"),
            status=ReservationStatus.ACTIVE,
        )
    )
    db_session.commit()

    event = parse_booking_webhook(db_session, _booking_webhook_payload())  # 2026-11-05 -> 2026-11-08
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.CONFLICT

    all_reservations = db_session.execute(
        select(Reservation).where(Reservation.apartment_id == apartment_id)
    ).scalars().all()
    assert len(all_reservations) == 2


def test_apply_second_webhook_for_same_booking_updates_not_duplicates(db_session: Session):
    apartment_id = _g14_apartment_id(db_session)
    db_session.add(
        Beds24RoomMapping(apartment_id=apartment_id, beds24_property_id=349240, beds24_room_id=720636)
    )
    db_session.commit()

    first = apply_beds24_event(db_session, parse_booking_webhook(db_session, _booking_webhook_payload()))
    db_session.commit()

    second = apply_beds24_event(
        db_session,
        parse_booking_webhook(db_session, _booking_webhook_payload(price=300.00)),
    )
    db_session.commit()

    assert first.reservation.id == second.reservation.id
    reservations = db_session.execute(
        select(Reservation).where(Reservation.apartment_id == apartment_id)
    ).scalars().all()
    assert len(reservations) == 1
    assert float(reservations[0].price) == pytest.approx(300.00)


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


def test_webhook_rejects_missing_secret(client: TestClient):
    anon = TestClient(app)
    with anon:
        response = anon.post("/webhooks/beds24/bookings", json=_booking_webhook_payload())

    assert response.status_code == 401


def test_webhook_rejects_wrong_secret(client: TestClient):
    anon = TestClient(app)
    with anon:
        response = anon.post(
            "/webhooks/beds24/bookings",
            json=_booking_webhook_payload(),
            headers={"X-Beds24-Secret": "wrong-secret"},
        )

    assert response.status_code == 401


def test_webhook_accepts_correct_secret_and_queues_unmapped_booking(client: TestClient):
    anon = TestClient(app)
    with anon:
        response = anon.post(
            "/webhooks/beds24/bookings",
            json=_booking_webhook_payload(),
            headers={"X-Beds24-Secret": "test-webhook-secret"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["processed"] is True
    assert body["outcome"] == "QUEUED_FOR_REVIEW"

    queue = client.get("/kamm/unmatched").json()
    assert any(item["external_reservation_id"] == "beds24-999001" for item in queue)


def test_webhook_records_a_sync_run(client: TestClient):
    anon = TestClient(app)
    with anon:
        anon.post(
            "/webhooks/beds24/bookings",
            json=_booking_webhook_payload(),
            headers={"X-Beds24-Secret": "test-webhook-secret"},
        )

    runs = client.get("/sync-runs").json()
    assert any(r["job_type"] == "BEDS24_WEBHOOK" for r in runs)


def test_create_and_list_beds24_mapping(client: TestClient):
    apartments = client.get("/apartments").json()
    g14 = next(a for a in apartments if a["code"] == "G14")

    create_response = client.post(
        "/beds24-mappings",
        json={"apartment_id": g14["id"], "beds24_property_id": 349240, "beds24_room_id": 720636},
    )
    assert create_response.status_code == 201
    assert create_response.json()["apartment_code"] == "G14"

    mappings = client.get("/beds24-mappings").json()
    assert any(m["apartment_id"] == g14["id"] for m in mappings)


def test_duplicate_mapping_for_same_apartment_is_refused(client: TestClient):
    apartments = client.get("/apartments").json()
    g14 = next(a for a in apartments if a["code"] == "G14")

    client.post(
        "/beds24-mappings",
        json={"apartment_id": g14["id"], "beds24_property_id": 349240, "beds24_room_id": 720636},
    )
    response = client.post(
        "/beds24-mappings",
        json={"apartment_id": g14["id"], "beds24_property_id": 349240, "beds24_room_id": 720636},
    )

    assert response.status_code == 409


def test_update_mapping_can_clear_unit_id(client: TestClient):
    apartments = client.get("/apartments").json()
    g2 = next(a for a in apartments if a["code"] == "G2")

    created = client.post(
        "/beds24-mappings",
        json={
            "apartment_id": g2["id"],
            "beds24_property_id": 349241,
            "beds24_room_id": 720637,
            "beds24_unit_id": 1,
        },
    ).json()
    assert created["beds24_unit_id"] == 1

    updated = client.patch(f"/beds24-mappings/{created['id']}", json={"beds24_unit_id": None})
    assert updated.status_code == 200
    assert updated.json()["beds24_unit_id"] is None


def test_beds24_mappings_require_admin(client: TestClient):
    manager = TestClient(app)
    with manager:
        manager.post("/auth/login", json={"username": "manager", "password": "test-password"})
        response = manager.get("/beds24-mappings")

    assert response.status_code == 403


def _kamm_webhook_payload(**overrides) -> dict:
    return _booking_webhook_payload(
        id=999002,
        propertyId=350269,
        roomId=722630,  # One-Bedroom Apartment -> 28/29 (see KAMM_ROOM_TYPE_APARTMENT_CODES)
        unitId=5,
        firstName="Test",
        lastName="Guest",
        **overrides,
    )


def _apartment_id(session: Session, code: str) -> str:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one().id


def test_kamm_room_type_auto_places_when_apartment_free(db_session: Session):
    event = parse_booking_webhook(db_session, _kamm_webhook_payload())
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.APPLIED
    assert result.reservation is not None
    assert result.reservation.apartment_id == _apartment_id(db_session, "28")
    assert result.reservation.status == ReservationStatus.ACTIVE

    item = db_session.get(UnmatchedImportItem, result.queue_item.id)
    assert item.status.value == "RESOLVED"
    assert item.resolved_reservation_id == result.reservation.id
    assert item.resolved_apartment_id == _apartment_id(db_session, "28")


def test_kamm_room_type_picks_second_candidate_when_first_occupied(db_session: Session):
    db_session.add(
        Reservation(
            apartment_id=_apartment_id(db_session, "28"),
            channel=Channel.DIRECT,
            check_in=date_type(2026, 11, 5),
            check_out=date_type(2026, 11, 8),
            status=ReservationStatus.ACTIVE,
        )
    )
    db_session.commit()

    event = parse_booking_webhook(db_session, _kamm_webhook_payload())
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.APPLIED
    assert result.reservation.apartment_id == _apartment_id(db_session, "29")


def test_kamm_room_type_falls_back_to_queue_when_all_occupied(db_session: Session):
    for code in ("28", "29"):
        db_session.add(
            Reservation(
                apartment_id=_apartment_id(db_session, code),
                channel=Channel.DIRECT,
                check_in=date_type(2026, 11, 5),
                check_out=date_type(2026, 11, 8),
                status=ReservationStatus.ACTIVE,
            )
        )
    db_session.commit()

    event = parse_booking_webhook(db_session, _kamm_webhook_payload())
    result = apply_beds24_event(db_session, event)
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.QUEUED_FOR_REVIEW
    assert result.queue_item.status.value == "PENDING"
    assert result.queue_item.room_type_label == "One-Bedroom Apartment"


def test_kamm_auto_placement_ignores_gmail_sourced_items(db_session: Session):
    # A Gmail-sourced KAMM item never has a room_type_label (Booking's
    # notification email doesn't say which room type either), so it must
    # never be auto-placed even though it shares the same review queue.
    item = UnmatchedImportItem(
        channel=Channel.BOOKING,
        external_reservation_id="6392460212",
        check_in=date_type(2026, 11, 5),
        check_out=date_type(2026, 11, 8),
        status=ImportItemStatus.PENDING,
    )
    db_session.add(item)
    db_session.commit()

    from gs_pms.importers.beds24_import import Beds24WebhookResult, _maybe_auto_place_kamm

    result = _maybe_auto_place_kamm(
        db_session, Beds24WebhookResult(outcome=Beds24WebhookOutcome.QUEUED_FOR_REVIEW, detail="", queue_item=item)
    )
    db_session.commit()

    assert result.outcome == Beds24WebhookOutcome.QUEUED_FOR_REVIEW
    assert item.status.value == "PENDING"


class _FakeBeds24Client:
    def __init__(self, bookings):
        self._bookings = bookings

    def get_bookings(self, property_id):
        return self._bookings


def _health_check_mapping(session: Session) -> Beds24RoomMapping:
    mapping = Beds24RoomMapping(
        apartment_id=_g14_apartment_id(session), beds24_property_id=349240, beds24_room_id=720636
    )
    session.add(mapping)
    session.commit()
    return mapping


def test_health_check_finds_no_gaps_when_booking_already_recorded(db_session: Session, monkeypatch):
    mapping = _health_check_mapping(db_session)
    db_session.add(
        Reservation(
            apartment_id=mapping.apartment_id,
            channel=Channel.BOOKING,
            external_reservation_id="beds24-555001",
            check_in=date_type(2026, 11, 5),
            check_out=date_type(2026, 11, 8),
            status=ReservationStatus.ACTIVE,
        )
    )
    db_session.commit()

    import gs_pms.beds24_health as beds24_health

    monkeypatch.setattr(
        beds24_health,
        "Beds24Client",
        lambda: _FakeBeds24Client(
            [{"id": 555001, "status": "confirmed", "arrival": "2026-11-05", "departure": "2026-11-08"}]
        ),
    )

    result = beds24_health.check_beds24_property_health(db_session, mapping)

    assert result.bookings_checked == 1
    assert result.missing == []


def test_health_check_flags_a_missing_booking(db_session: Session, monkeypatch):
    mapping = _health_check_mapping(db_session)

    import gs_pms.beds24_health as beds24_health

    monkeypatch.setattr(
        beds24_health,
        "Beds24Client",
        lambda: _FakeBeds24Client(
            [
                {
                    "id": 555002,
                    "status": "new",
                    "firstName": "Viktoriia",
                    "lastName": "Deligurska",
                    "arrival": "2026-08-28",
                    "departure": "2026-08-29",
                }
            ]
        ),
    )

    result = beds24_health.check_beds24_property_health(db_session, mapping)

    assert result.bookings_checked == 1
    assert len(result.missing) == 1
    assert "beds24-555002" in result.missing[0]
    assert "Viktoriia Deligurska" in result.missing[0]


def test_health_check_matches_a_beds24_booking_recorded_under_a_different_id(db_session: Session, monkeypatch):
    # e.g. the iCal feed created this reservation first and Beds24 only
    # confirmed/enriched it later, keeping the iCal UID as its
    # external_reservation_id rather than the Beds24 booking id.
    mapping = _health_check_mapping(db_session)
    db_session.add(
        Reservation(
            apartment_id=mapping.apartment_id,
            channel=Channel.AIRBNB,
            external_reservation_id="some-airbnb-ical-uid@airbnb.com",
            check_in=date_type(2026, 8, 29),
            check_out=date_type(2026, 8, 30),
            status=ReservationStatus.ACTIVE,
        )
    )
    db_session.commit()

    import gs_pms.beds24_health as beds24_health

    monkeypatch.setattr(
        beds24_health,
        "Beds24Client",
        lambda: _FakeBeds24Client(
            [{"id": 92079406, "status": "confirmed", "arrival": "2026-08-29", "departure": "2026-08-30"}]
        ),
    )

    result = beds24_health.check_beds24_property_health(db_session, mapping)

    assert result.missing == []


def test_health_check_ignores_cancelled_bookings(db_session: Session, monkeypatch):
    mapping = _health_check_mapping(db_session)

    import gs_pms.beds24_health as beds24_health

    monkeypatch.setattr(
        beds24_health,
        "Beds24Client",
        lambda: _FakeBeds24Client(
            [{"id": 555003, "status": "cancelled", "arrival": "2026-11-05", "departure": "2026-11-08"}]
        ),
    )

    result = beds24_health.check_beds24_property_health(db_session, mapping)

    assert result.missing == []


def test_health_check_ignores_bookings_already_pending_in_queue(db_session: Session, monkeypatch):
    mapping = _health_check_mapping(db_session)
    db_session.add(
        UnmatchedImportItem(
            channel=Channel.BOOKING, external_reservation_id="beds24-555004", status=ImportItemStatus.PENDING
        )
    )
    db_session.commit()

    import gs_pms.beds24_health as beds24_health

    monkeypatch.setattr(
        beds24_health,
        "Beds24Client",
        lambda: _FakeBeds24Client(
            [{"id": 555004, "status": "new", "arrival": "2026-11-05", "departure": "2026-11-08"}]
        ),
    )

    result = beds24_health.check_beds24_property_health(db_session, mapping)

    assert result.missing == []


def test_health_check_endpoint_requires_admin(client: TestClient):
    manager = TestClient(app)
    with manager:
        manager.post("/auth/login", json={"username": "manager", "password": "test-password"})
        response = manager.post("/beds24-mappings/does-not-exist/health-check")

    assert response.status_code == 403
