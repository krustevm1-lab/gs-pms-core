"""iCal ingestion for a shared-inventory pool (e.g. Airbnb AIRBNB-G2-G6).

Unlike importers/ical.py (one feed = one known apartment), a shared feed's
events don't identify a physical apartment at all - that's exactly what
shared_inventory.evaluate_shared_assignment exists to resolve. So this
module's job is narrower: turn feed events into SharedQueueItem rows with a
freshly-computed decision snapshot for display, and reconcile removals. It
deliberately does NOT create a reservation itself, even for an unambiguous
AUTO_ASSIGN case - that still goes through resolve_shared_queue_item as an
explicit, logged action (same as the reference gs-pms-frontend app, which
required an operator click even when the apartment was pre-filled).
"""

from __future__ import annotations

import dataclasses

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.availability import cancel_reservation
from gs_pms.domain.enums import ReservationStatus
from gs_pms.domain.models import Reservation, SharedInventoryGroup, SharedQueueItem
from gs_pms.importers.ical import DEFAULT_MAX_UNEXPLAINED_CANCELLATIONS, parse_ical_feed
from gs_pms.shared_inventory import evaluate_shared_assignment


@dataclasses.dataclass
class SharedIcalSyncResult:
    events_seen: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    cancelled: int = 0
    removed_from_queue: int = 0
    skipped: list[str] = dataclasses.field(default_factory=list)
    warnings: list[str] = dataclasses.field(default_factory=list)


def sync_shared_ical_feed(
    session: Session,
    group: SharedInventoryGroup,
    ics_text: str,
    *,
    max_unexplained_cancellations: int | None = DEFAULT_MAX_UNEXPLAINED_CANCELLATIONS,
) -> SharedIcalSyncResult:
    events = parse_ical_feed(ics_text)
    result = SharedIcalSyncResult(events_seen=len(events))

    seen_uids: set[str] = set()

    for event in events:
        if not event.uid:
            result.skipped.append(
                f"Event at {event.check_in} has no UID - skipped, cannot safely deduplicate."
            )
            continue

        if event.check_out <= event.check_in:
            result.skipped.append(
                f"Event {event.uid} has check_out <= check_in ({event.check_in} -> "
                f"{event.check_out}) - skipped as invalid."
            )
            continue

        seen_uids.add(event.uid)

        existing = session.execute(
            select(SharedQueueItem).where(
                SharedQueueItem.shared_inventory_group_id == group.id,
                SharedQueueItem.external_event_id == event.uid,
            )
        ).scalar_one_or_none()

        if existing is not None and existing.resolved_reservation_id:
            # Already committed to a physical reservation by an operator -
            # never overwritten by a routine sync.
            result.unchanged += 1
            continue

        evaluation = evaluate_shared_assignment(session, group, event.check_in, event.check_out)

        if existing is None:
            item = SharedQueueItem(
                shared_inventory_group_id=group.id,
                external_event_id=event.uid,
                check_in=event.check_in,
                check_out=event.check_out,
                raw_summary=event.summary,
                decision=evaluation.decision,
            )
            session.add(item)
            session.flush()
            result.created += 1
        else:
            dates_changed = (
                existing.check_in != event.check_in or existing.check_out != event.check_out
            )
            existing.check_in = event.check_in
            existing.check_out = event.check_out
            existing.raw_summary = event.summary
            existing.decision = evaluation.decision

            if dates_changed:
                result.updated += 1
            else:
                result.unchanged += 1

    _reconcile_removed_shared_events(
        session, group, seen_uids, result, max_unexplained_cancellations
    )

    return result


def _reconcile_removed_shared_events(
    session: Session,
    group: SharedInventoryGroup,
    seen_uids: set[str],
    result: SharedIcalSyncResult,
    max_unexplained_cancellations: int | None,
) -> None:
    all_items = session.execute(
        select(SharedQueueItem).where(SharedQueueItem.shared_inventory_group_id == group.id)
    ).scalars().all()

    missing = [item for item in all_items if item.external_event_id not in seen_uids]

    if not missing:
        return

    # Never-resolved items that vanished never became a reservation - the
    # queue itself is disposable state, just drop them.
    unresolved_missing = [item for item in missing if not item.resolved_reservation_id]
    for item in unresolved_missing:
        session.delete(item)
    result.removed_from_queue += len(unresolved_missing)

    resolved_missing = [item for item in missing if item.resolved_reservation_id]
    if not resolved_missing:
        return

    if (
        max_unexplained_cancellations is not None
        and len(resolved_missing) > max_unexplained_cancellations
    ):
        result.warnings.append(
            f"{len(resolved_missing)} already-resolved shared reservations are missing from "
            f"this feed sync, above the safety threshold of {max_unexplained_cancellations}. "
            "Skipped automatic cancellation - this usually means a bad or partial feed fetch. "
            "Review manually before re-syncing."
        )
        return

    for item in resolved_missing:
        reservation = session.get(Reservation, item.resolved_reservation_id)

        if reservation is not None and reservation.status == ReservationStatus.ACTIVE:
            cancel_reservation(
                session,
                reservation,
                reason="No longer present in the synced shared iCal feed.",
            )
            result.cancelled += 1
