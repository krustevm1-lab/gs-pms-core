"""Shared-inventory assignment engine (e.g. Airbnb AIRBNB-G2-G6 pool).

Rules (fixed, non-negotiable - see project memory gs-pms-shared-inventory-g2g6):
  - exactly one physical apartment in the group is free  -> AUTO_ASSIGN to it
  - zero apartments are free                              -> CONFLICT, no reservation
  - two or more apartments are free                       -> REVIEW, operator decides
A shared event must never produce more than one physical reservation.
"""

from __future__ import annotations

import dataclasses
import datetime

from sqlalchemy.orm import Session

from gs_pms.audit import record_audit_event
from gs_pms.availability import (
    ReservationConflictError,
    create_reservation,
    is_apartment_available,
)
from gs_pms.domain.enums import AuditAction, SharedDecision
from gs_pms.domain.models import Apartment, Reservation, SharedInventoryGroup, SharedQueueItem


@dataclasses.dataclass
class ApartmentAvailability:
    apartment: Apartment
    available: bool


@dataclasses.dataclass
class SharedAssignmentEvaluation:
    decision: SharedDecision
    options: list[ApartmentAvailability]
    automatic_apartment: Apartment | None


def evaluate_shared_assignment(
    session: Session,
    group: SharedInventoryGroup,
    check_in: datetime.date,
    check_out: datetime.date,
) -> SharedAssignmentEvaluation:
    options = [
        ApartmentAvailability(
            apartment=apartment,
            available=is_apartment_available(session, apartment.id, check_in, check_out),
        )
        for apartment in group.apartments
    ]

    free = [option for option in options if option.available]

    if len(free) == 0:
        return SharedAssignmentEvaluation(SharedDecision.CONFLICT, options, None)

    if len(free) == 1:
        return SharedAssignmentEvaluation(SharedDecision.AUTO_ASSIGN, options, free[0].apartment)

    # Two or more free apartments: not enough information to pick safely.
    return SharedAssignmentEvaluation(SharedDecision.REVIEW, options, None)


class SharedAssignmentBlockedError(Exception):
    pass


def resolve_shared_queue_item(
    session: Session,
    queue_item: SharedQueueItem,
    group: SharedInventoryGroup,
    *,
    apartment_id: str | None = None,
    note: str | None = None,
    actor: str | None = None,
) -> tuple[Reservation, SharedDecision]:
    """Commit a shared queue item to exactly one physical reservation.

    `apartment_id` is required for operator-driven REVIEW resolutions and is
    ignored (and re-derived) for AUTO_ASSIGN so the engine, not the caller,
    picks the apartment in the unambiguous case.
    """
    evaluation = evaluate_shared_assignment(session, group, queue_item.check_in, queue_item.check_out)

    if evaluation.decision == SharedDecision.CONFLICT:
        queue_item.decision = SharedDecision.CONFLICT
        session.flush()
        raise SharedAssignmentBlockedError(
            "All apartments in the shared group are occupied for this stay. Assignment is blocked."
        )

    if evaluation.decision == SharedDecision.AUTO_ASSIGN:
        target = evaluation.automatic_apartment
    else:
        if apartment_id is None:
            queue_item.decision = SharedDecision.REVIEW
            session.flush()
            raise SharedAssignmentBlockedError(
                "More than one apartment is available. Operator must select one explicitly."
            )

        target = next((o.apartment for o in evaluation.options if o.apartment.id == apartment_id), None)

        if target is None:
            raise SharedAssignmentBlockedError("Selected apartment is not part of this shared group.")

        selected_option = next(o for o in evaluation.options if o.apartment.id == apartment_id)

        if not selected_option.available:
            raise SharedAssignmentBlockedError("Selected apartment is no longer available for this stay.")

    try:
        reservation = create_reservation(
            session,
            apartment_id=target.id,
            channel=group.channel,
            check_in=queue_item.check_in,
            check_out=queue_item.check_out,
            external_reservation_id=queue_item.external_event_id,
            notes=note,
            shared_inventory_group_id=group.id,
        )
    except ReservationConflictError as exc:
        raise SharedAssignmentBlockedError(
            "Availability changed since this item was queued; assignment is blocked."
        ) from exc

    queue_item.decision = evaluation.decision
    queue_item.assigned_apartment_id = target.id
    queue_item.resolved_reservation_id = reservation.id

    record_audit_event(
        session,
        action=AuditAction.SHARED_ASSIGNMENT_RESOLVED,
        entity_type="SharedQueueItem",
        entity_id=queue_item.id,
        summary=(
            f"Assigned shared group {group.code} event {queue_item.external_event_id} to "
            f"{target.code} ({evaluation.decision.value}, {queue_item.check_in} -> "
            f"{queue_item.check_out})."
        ),
        after_state=f"decision={evaluation.decision.value}, apartment={target.code}",
        actor=actor,
    )

    session.flush()

    return reservation, evaluation.decision
