import datetime

from sqlalchemy import select

from gs_pms.audit import list_recent_audit_entries, record_audit_event
from gs_pms.availability import cancel_reservation, create_reservation
from gs_pms.domain.enums import AuditAction, Channel
from gs_pms.domain.models import Apartment, AuditLogEntry


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def test_record_and_list_audit_entry(seeded_session):
    entry = record_audit_event(
        seeded_session,
        action=AuditAction.RESERVATION_CREATED,
        entity_type="Reservation",
        entity_id="some-id",
        summary="Test entry.",
    )

    entries = list_recent_audit_entries(seeded_session)

    assert len(entries) == 1
    assert entries[0].id == entry.id
    assert entries[0].summary == "Test entry."


def test_entries_are_ordered_newest_first(seeded_session):
    for i in range(3):
        record_audit_event(
            seeded_session,
            action=AuditAction.RESERVATION_CREATED,
            entity_type="Reservation",
            entity_id=f"id-{i}",
            summary=f"Entry {i}",
        )

    entries = list_recent_audit_entries(seeded_session)

    assert [e.entity_id for e in entries] == ["id-2", "id-1", "id-0"]


def test_entries_are_never_mutated_by_cancellation(seeded_session):
    """Sanity check on the append-only claim: cancelling a reservation later
    doesn't rewrite an earlier audit entry about it."""
    a5 = _apartment(seeded_session, "A5")
    reservation = create_reservation(
        seeded_session,
        apartment_id=a5.id,
        channel=Channel.DIRECT,
        check_in=datetime.date(2026, 9, 10),
        check_out=datetime.date(2026, 9, 15),
    )

    entry = record_audit_event(
        seeded_session,
        action=AuditAction.RESERVATION_CREATED,
        entity_type="Reservation",
        entity_id=reservation.id,
        summary="Created.",
        after_state="status=ACTIVE",
    )

    cancel_reservation(seeded_session, reservation)

    reloaded = seeded_session.get(AuditLogEntry, entry.id)
    assert reloaded.after_state == "status=ACTIVE"
    assert reloaded.summary == "Created."
