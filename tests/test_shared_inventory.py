import datetime

import pytest
from sqlalchemy import select

from gs_pms.availability import create_reservation
from gs_pms.domain.enums import Channel, SharedDecision
from gs_pms.domain.models import Apartment, SharedInventoryGroup
from gs_pms.shared_inventory import (
    SharedAssignmentBlockedError,
    evaluate_shared_assignment,
)

CHECK_IN = datetime.date(2026, 9, 10)
CHECK_OUT = datetime.date(2026, 9, 15)


def _apartment(session, code: str) -> Apartment:
    return session.execute(select(Apartment).where(Apartment.code == code)).scalar_one()


def _g2_g6_group(session) -> SharedInventoryGroup:
    return session.execute(
        select(SharedInventoryGroup).where(SharedInventoryGroup.code == "AIRBNB-G2-G6")
    ).scalar_one()


def test_g2_free_g6_busy_auto_assigns_g2(seeded_session):
    g6 = _apartment(seeded_session, "G6")
    create_reservation(
        seeded_session,
        apartment_id=g6.id,
        channel=Channel.DIRECT,
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
    )

    group = _g2_g6_group(seeded_session)
    evaluation = evaluate_shared_assignment(seeded_session, group, CHECK_IN, CHECK_OUT)

    assert evaluation.decision == SharedDecision.AUTO_ASSIGN
    assert evaluation.automatic_apartment.code == "G2"


def test_g2_busy_g6_free_auto_assigns_g6(seeded_session):
    g2 = _apartment(seeded_session, "G2")
    create_reservation(
        seeded_session,
        apartment_id=g2.id,
        channel=Channel.DIRECT,
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
    )

    group = _g2_g6_group(seeded_session)
    evaluation = evaluate_shared_assignment(seeded_session, group, CHECK_IN, CHECK_OUT)

    assert evaluation.decision == SharedDecision.AUTO_ASSIGN
    assert evaluation.automatic_apartment.code == "G6"


def test_both_free_requires_review(seeded_session):
    group = _g2_g6_group(seeded_session)
    evaluation = evaluate_shared_assignment(seeded_session, group, CHECK_IN, CHECK_OUT)

    assert evaluation.decision == SharedDecision.REVIEW
    assert evaluation.automatic_apartment is None
    assert {o.apartment.code for o in evaluation.options if o.available} == {"G2", "G6"}


def test_both_busy_is_a_conflict_and_blocks_assignment(seeded_session):
    g2 = _apartment(seeded_session, "G2")
    g6 = _apartment(seeded_session, "G6")

    for apartment in (g2, g6):
        create_reservation(
            seeded_session,
            apartment_id=apartment.id,
            channel=Channel.DIRECT,
            check_in=CHECK_IN,
            check_out=CHECK_OUT,
        )

    group = _g2_g6_group(seeded_session)
    evaluation = evaluate_shared_assignment(seeded_session, group, CHECK_IN, CHECK_OUT)

    assert evaluation.decision == SharedDecision.CONFLICT
    assert evaluation.automatic_apartment is None


def test_shared_event_never_creates_two_reservations(seeded_session):
    """A single shared Airbnb event must resolve to exactly one physical reservation."""
    from gs_pms.domain.models import Reservation, SharedQueueItem
    from gs_pms.shared_inventory import resolve_shared_queue_item

    g6 = _apartment(seeded_session, "G6")
    create_reservation(
        seeded_session,
        apartment_id=g6.id,
        channel=Channel.DIRECT,
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
    )

    group = _g2_g6_group(seeded_session)
    queue_item = SharedQueueItem(
        shared_inventory_group_id=group.id,
        external_event_id="AIRBNB-EVT-1",
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
    )
    seeded_session.add(queue_item)
    seeded_session.flush()

    reservation, decision = resolve_shared_queue_item(seeded_session, queue_item, group)

    assert decision == SharedDecision.AUTO_ASSIGN
    assert reservation.apartment_id == _apartment(seeded_session, "G2").id

    all_reservations_for_event = (
        seeded_session.execute(
            select(Reservation).where(
                Reservation.external_reservation_id == "AIRBNB-EVT-1"
            )
        )
        .scalars()
        .all()
    )
    assert len(all_reservations_for_event) == 1


def test_review_requires_explicit_apartment_choice(seeded_session):
    from gs_pms.domain.models import SharedQueueItem
    from gs_pms.shared_inventory import resolve_shared_queue_item

    group = _g2_g6_group(seeded_session)
    queue_item = SharedQueueItem(
        shared_inventory_group_id=group.id,
        external_event_id="AIRBNB-EVT-2",
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
    )
    seeded_session.add(queue_item)
    seeded_session.flush()

    with pytest.raises(SharedAssignmentBlockedError):
        resolve_shared_queue_item(seeded_session, queue_item, group)

    assert queue_item.decision == SharedDecision.REVIEW
    assert queue_item.resolved_reservation_id is None


def test_conflict_blocks_assignment_even_if_apartment_requested(seeded_session):
    from gs_pms.domain.models import SharedQueueItem
    from gs_pms.shared_inventory import resolve_shared_queue_item

    g2 = _apartment(seeded_session, "G2")
    g6 = _apartment(seeded_session, "G6")

    for apartment in (g2, g6):
        create_reservation(
            seeded_session,
            apartment_id=apartment.id,
            channel=Channel.DIRECT,
            check_in=CHECK_IN,
            check_out=CHECK_OUT,
        )

    group = _g2_g6_group(seeded_session)
    queue_item = SharedQueueItem(
        shared_inventory_group_id=group.id,
        external_event_id="AIRBNB-EVT-3",
        check_in=CHECK_IN,
        check_out=CHECK_OUT,
    )
    seeded_session.add(queue_item)
    seeded_session.flush()

    with pytest.raises(SharedAssignmentBlockedError):
        resolve_shared_queue_item(seeded_session, queue_item, group, apartment_id=g2.id)

    assert queue_item.decision == SharedDecision.CONFLICT
