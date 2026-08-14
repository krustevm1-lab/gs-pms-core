import datetime

from sqlalchemy import select

from gs_pms.availability import create_reservation
from gs_pms.domain.enums import Channel, ReservationStatus, SharedDecision
from gs_pms.domain.models import Apartment, Reservation, SharedInventoryGroup, SharedQueueItem
from gs_pms.importers.shared_ical import sync_shared_ical_feed
from gs_pms.shared_inventory import resolve_shared_queue_item

CHECK_IN = "20260910"
CHECK_OUT = "20260915"
CHECK_IN_DATE = datetime.date(2026, 9, 10)
CHECK_OUT_DATE = datetime.date(2026, 9, 15)


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def _group(session) -> SharedInventoryGroup:
    return session.execute(
        select(SharedInventoryGroup).where(SharedInventoryGroup.code == "AIRBNB-G2-G6")
    ).scalar_one()


def _ics(*events: str) -> str:
    body = "\n".join(events)
    return f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Test//EN\n{body}\nEND:VCALENDAR\n"


def _event(uid: str, check_in: str, check_out: str, summary: str = "Not available") -> str:
    return "\n".join(
        [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTART;VALUE=DATE:{check_in}",
            f"DTEND;VALUE=DATE:{check_out}",
            f"SUMMARY:{summary}",
            "END:VEVENT",
        ]
    )


def test_sync_creates_queue_item_with_review_decision_when_both_free(seeded_session):
    group = _group(seeded_session)
    ics = _ics(_event("evt-1", CHECK_IN, CHECK_OUT))

    result = sync_shared_ical_feed(seeded_session, group, ics)

    assert result.created == 1
    item = seeded_session.execute(
        select(SharedQueueItem).where(SharedQueueItem.external_event_id == "evt-1")
    ).scalar_one()
    assert item.decision == SharedDecision.REVIEW
    assert item.resolved_reservation_id is None


def test_sync_computes_auto_assign_decision_when_one_apartment_busy(seeded_session):
    g6 = _apartment(seeded_session, "G6")
    create_reservation(
        seeded_session,
        apartment_id=g6.id,
        channel=Channel.DIRECT,
        check_in=CHECK_IN_DATE,
        check_out=CHECK_OUT_DATE,
    )

    group = _group(seeded_session)
    sync_shared_ical_feed(seeded_session, group, _ics(_event("evt-1", CHECK_IN, CHECK_OUT)))

    item = seeded_session.execute(
        select(SharedQueueItem).where(SharedQueueItem.external_event_id == "evt-1")
    ).scalar_one()
    assert item.decision == SharedDecision.AUTO_ASSIGN


def test_repeat_sync_does_not_duplicate_queue_items(seeded_session):
    group = _group(seeded_session)
    ics = _ics(_event("evt-1", CHECK_IN, CHECK_OUT))

    sync_shared_ical_feed(seeded_session, group, ics)
    result = sync_shared_ical_feed(seeded_session, group, ics)

    assert result.created == 0
    assert result.unchanged == 1

    items = seeded_session.execute(
        select(SharedQueueItem).where(SharedQueueItem.external_event_id == "evt-1")
    ).scalars().all()
    assert len(items) == 1


def test_sync_updates_dates_for_unresolved_item(seeded_session):
    group = _group(seeded_session)

    sync_shared_ical_feed(seeded_session, group, _ics(_event("evt-1", CHECK_IN, CHECK_OUT)))
    result = sync_shared_ical_feed(
        seeded_session, group, _ics(_event("evt-1", "20260912", "20260918"))
    )

    assert result.updated == 1
    item = seeded_session.execute(
        select(SharedQueueItem).where(SharedQueueItem.external_event_id == "evt-1")
    ).scalar_one()
    assert item.check_in == datetime.date(2026, 9, 12)


def test_sync_never_overwrites_an_already_resolved_item(seeded_session):
    group = _group(seeded_session)
    g6 = _apartment(seeded_session, "G6")
    create_reservation(
        seeded_session,
        apartment_id=g6.id,
        channel=Channel.DIRECT,
        check_in=CHECK_IN_DATE,
        check_out=CHECK_OUT_DATE,
    )

    sync_shared_ical_feed(seeded_session, group, _ics(_event("evt-1", CHECK_IN, CHECK_OUT)))
    item = seeded_session.execute(
        select(SharedQueueItem).where(SharedQueueItem.external_event_id == "evt-1")
    ).scalar_one()

    resolve_shared_queue_item(seeded_session, item, group)
    assert item.resolved_reservation_id is not None
    resolved_reservation_id = item.resolved_reservation_id

    # Feed later shows different (bogus/stale) dates for the same event -
    # a resolved item must never be silently rewritten by routine sync.
    result = sync_shared_ical_feed(
        seeded_session, group, _ics(_event("evt-1", "20260101", "20260105"))
    )

    assert result.unchanged == 1
    assert item.check_in == CHECK_IN_DATE
    assert item.resolved_reservation_id == resolved_reservation_id


def test_unresolved_item_removed_from_feed_is_dropped_from_queue(seeded_session):
    group = _group(seeded_session)

    sync_shared_ical_feed(
        seeded_session,
        group,
        _ics(_event("evt-1", CHECK_IN, CHECK_OUT), _event("evt-2", "20260920", "20260925")),
    )
    result = sync_shared_ical_feed(seeded_session, group, _ics(_event("evt-2", "20260920", "20260925")))

    assert result.removed_from_queue == 1
    remaining = seeded_session.execute(select(SharedQueueItem)).scalars().all()
    assert {i.external_event_id for i in remaining} == {"evt-2"}


def test_resolved_item_removed_from_feed_cancels_its_reservation(seeded_session):
    group = _group(seeded_session)
    g6 = _apartment(seeded_session, "G6")
    create_reservation(
        seeded_session,
        apartment_id=g6.id,
        channel=Channel.DIRECT,
        check_in=CHECK_IN_DATE,
        check_out=CHECK_OUT_DATE,
    )

    sync_shared_ical_feed(seeded_session, group, _ics(_event("evt-1", CHECK_IN, CHECK_OUT)))
    item = seeded_session.execute(
        select(SharedQueueItem).where(SharedQueueItem.external_event_id == "evt-1")
    ).scalar_one()
    reservation, _decision = resolve_shared_queue_item(seeded_session, item, group)

    result = sync_shared_ical_feed(seeded_session, group, _ics())

    assert result.cancelled == 1
    reloaded = seeded_session.get(Reservation, reservation.id)
    assert reloaded.status == ReservationStatus.CANCELLED


def test_safety_threshold_blocks_mass_cancellation_of_resolved_items(seeded_session):
    group = _group(seeded_session)
    g2 = _apartment(seeded_session, "G2")

    # Resolve two shared items directly (bypassing sync) to simulate an
    # established, busy history for the group.
    for i, (ci, co) in enumerate([("20260901", "20260905"), ("20260910", "20260915")]):
        item = SharedQueueItem(
            shared_inventory_group_id=group.id,
            external_event_id=f"evt-{i}",
            check_in=datetime.date.fromisoformat(f"{ci[:4]}-{ci[4:6]}-{ci[6:]}"),
            check_out=datetime.date.fromisoformat(f"{co[:4]}-{co[4:6]}-{co[6:]}"),
        )
        seeded_session.add(item)
        seeded_session.flush()
        resolve_shared_queue_item(seeded_session, item, group, apartment_id=g2.id)

    result = sync_shared_ical_feed(seeded_session, group, _ics(), max_unexplained_cancellations=1)

    assert result.cancelled == 0
    assert result.warnings

    active = seeded_session.execute(
        select(Reservation).where(Reservation.status == ReservationStatus.ACTIVE)
    ).scalars().all()
    assert len(active) == 2


def test_invalid_events_are_skipped(seeded_session):
    group = _group(seeded_session)
    ics = _ics(
        "BEGIN:VEVENT\nDTSTART;VALUE=DATE:20260910\nDTEND;VALUE=DATE:20260915\n"
        "SUMMARY:No UID\nEND:VEVENT"
    )

    result = sync_shared_ical_feed(seeded_session, group, ics)

    assert result.created == 0
    assert len(result.skipped) == 1
