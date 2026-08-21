"""Housekeeping: the day's cleaning tasks, plus the token that gates the
public cleaner view (housekeeping_cleaner router) - HMAC-derived from
SESSION_SECRET, same technique as ical_export.py's per-listing export
tokens, except there's exactly one of these (the cleaner list isn't
scoped to a single resource), so it signs a fixed constant instead of a
row id. Business logic lives here, not in the routers, since two routers
now share it: the authenticated Manager/Admin view and the public,
token-gated cleaner view.

One reservation can produce up to three separate tasks, each independently
markable done:
  - ARRIVAL: check-in day - prep + restock before the new guest arrives.
  - DEPARTURE: check-out day - the post-checkout turnover clean.
  - INTERIM: one mid-stay clean for a long-enough stay, on
    check_in + (nights // 2) days - never for a 3-night-or-shorter stay.
    That formula was picked to match the confirmed examples exactly: a
    4-night stay (nights=4) lands on day 3 (2 days after check-in, i.e.
    the 3rd calendar day of the stay), a 5-night stay also lands on day 3,
    a 7-night stay on day 4, a 10-night stay on day 6 - roughly centered,
    always a single clean regardless of how long the stay runs.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import hmac
import os

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.domain.enums import CleaningStatus, CleaningTaskType, ReservationStatus
from gs_pms.domain.models import CleaningTask, Reservation

# How far back/forward the internal (Manager/Admin) list looks by default.
# Wide enough to catch a task that slipped by without being marked, narrow
# enough that the list stays a working list, not a full reservation history.
DEFAULT_LOOKBACK_DAYS = 3
DEFAULT_LOOKAHEAD_DAYS = 14

# Minimum nights for a stay to get a mid-stay clean at all.
INTERIM_MIN_NIGHTS = 4

_CLEANER_TOKEN_MESSAGE = b"housekeeping-cleaner"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def cleaner_token() -> str:
    secret = os.environ.get("SESSION_SECRET", "")
    return hmac.new(secret.encode(), _CLEANER_TOKEN_MESSAGE, hashlib.sha256).hexdigest()


def verify_cleaner_token(token: str) -> bool:
    return hmac.compare_digest(cleaner_token(), token)


def interim_task_date(check_in: datetime.date, nights: int) -> datetime.date | None:
    if nights < INTERIM_MIN_NIGHTS:
        return None
    return check_in + datetime.timedelta(days=nights // 2)


@dataclasses.dataclass
class CleaningTaskItem:
    reservation_id: str
    task_type: CleaningTaskType
    apartment_id: str
    apartment_code: str
    task_date: datetime.date
    guest_name: str | None
    hour: datetime.time | None
    status: CleaningStatus
    notes: str | None
    completed_at: datetime.datetime | None


def _task_hour(reservation: Reservation, task_type: CleaningTaskType) -> datetime.time | None:
    if task_type == CleaningTaskType.ARRIVAL:
        return reservation.check_in_time
    if task_type == CleaningTaskType.DEPARTURE:
        return reservation.check_out_time
    return None


def _existing_tasks(
    session: Session, reservation_ids: list[str]
) -> dict[tuple[str, CleaningTaskType], CleaningTask]:
    if not reservation_ids:
        return {}

    rows = session.execute(
        select(CleaningTask).where(CleaningTask.reservation_id.in_(reservation_ids))
    ).scalars()
    return {(task.reservation_id, task.task_type): task for task in rows}


def list_cleaning_tasks(
    session: Session,
    *,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
) -> list[CleaningTaskItem]:
    today = _utcnow().date()
    from_date = from_date or today - datetime.timedelta(days=DEFAULT_LOOKBACK_DAYS)
    to_date = to_date or today + datetime.timedelta(days=DEFAULT_LOOKAHEAD_DAYS)

    # Net wide enough to catch every reservation that could produce a task
    # in [from_date, to_date] - including a long stay whose interim day
    # falls inside the window even though its check_in/check_out don't.
    stmt = (
        select(Reservation)
        .options(selectinload(Reservation.apartment), selectinload(Reservation.guest))
        .where(
            Reservation.status == ReservationStatus.ACTIVE,
            Reservation.check_in <= to_date,
            Reservation.check_out >= from_date,
        )
    )
    reservations = session.execute(stmt).scalars().all()

    candidates: list[tuple[Reservation, CleaningTaskType, datetime.date]] = []
    for reservation in reservations:
        nights = (reservation.check_out - reservation.check_in).days

        if from_date <= reservation.check_in <= to_date:
            candidates.append((reservation, CleaningTaskType.ARRIVAL, reservation.check_in))
        if from_date <= reservation.check_out <= to_date:
            candidates.append((reservation, CleaningTaskType.DEPARTURE, reservation.check_out))

        interim_date = interim_task_date(reservation.check_in, nights)
        if interim_date is not None and from_date <= interim_date <= to_date:
            candidates.append((reservation, CleaningTaskType.INTERIM, interim_date))

    existing = _existing_tasks(session, [r.id for r, _, _ in candidates])

    items = [
        CleaningTaskItem(
            reservation_id=reservation.id,
            task_type=task_type,
            apartment_id=reservation.apartment_id,
            apartment_code=reservation.apartment.code,
            task_date=task_date,
            guest_name=reservation.guest.full_name if reservation.guest else None,
            hour=_task_hour(reservation, task_type),
            status=task.status if (task := existing.get((reservation.id, task_type))) else CleaningStatus.PENDING,
            notes=task.notes if task else None,
            completed_at=task.completed_at if task else None,
        )
        for reservation, task_type, task_date in candidates
    ]
    items.sort(key=lambda i: (i.task_date, i.apartment_code, i.task_type.value))

    return items


def _get_task(
    session: Session, reservation_id: str, task_type: CleaningTaskType
) -> tuple[Reservation, CleaningTask] | None:
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        return None

    task = session.execute(
        select(CleaningTask).where(
            CleaningTask.reservation_id == reservation_id, CleaningTask.task_type == task_type
        )
    ).scalar_one_or_none()

    if task is None:
        nights = (reservation.check_out - reservation.check_in).days
        task_date = {
            CleaningTaskType.ARRIVAL: reservation.check_in,
            CleaningTaskType.DEPARTURE: reservation.check_out,
            CleaningTaskType.INTERIM: interim_task_date(reservation.check_in, nights) or reservation.check_in,
        }[task_type]
        task = CleaningTask(reservation_id=reservation_id, task_type=task_type, task_date=task_date)
        session.add(task)

    return reservation, task


def _to_item(reservation: Reservation, task: CleaningTask) -> CleaningTaskItem:
    return CleaningTaskItem(
        reservation_id=reservation.id,
        task_type=task.task_type,
        apartment_id=reservation.apartment_id,
        apartment_code=reservation.apartment.code,
        task_date=task.task_date,
        guest_name=reservation.guest.full_name if reservation.guest else None,
        hour=_task_hour(reservation, task.task_type),
        status=task.status,
        notes=task.notes,
        completed_at=task.completed_at,
    )


def mark_task_clean(
    session: Session, reservation_id: str, task_type: CleaningTaskType, notes: str | None = None
) -> CleaningTaskItem | None:
    found = _get_task(session, reservation_id, task_type)

    if found is None:
        return None

    reservation, task = found
    task.status = CleaningStatus.DONE
    task.notes = notes
    task.completed_at = _utcnow()
    session.commit()

    return _to_item(reservation, task)


def mark_task_pending(
    session: Session, reservation_id: str, task_type: CleaningTaskType
) -> CleaningTaskItem | None:
    found = _get_task(session, reservation_id, task_type)

    if found is None:
        return None

    reservation, task = found
    task.status = CleaningStatus.PENDING
    task.completed_at = None
    session.commit()

    return _to_item(reservation, task)


def list_recent_activity(session: Session, *, limit: int = 20) -> list[CleaningTaskItem]:
    """Completed tasks, most recent first - the "how and when and what"
    view for Manager/Admin, reading straight off the stored rows rather
    than recomputing the three task-generation rules. CleaningTask has no
    `reservation` relationship of its own (reservation_id is a plain FK),
    so this joins explicitly rather than relying on one."""
    stmt = (
        select(CleaningTask, Reservation)
        .join(Reservation, CleaningTask.reservation_id == Reservation.id)
        .options(selectinload(Reservation.apartment), selectinload(Reservation.guest))
        .where(CleaningTask.status == CleaningStatus.DONE)
        .order_by(CleaningTask.completed_at.desc())
        .limit(limit)
    )
    rows = session.execute(stmt).all()

    return [
        CleaningTaskItem(
            reservation_id=reservation.id,
            task_type=task.task_type,
            apartment_id=reservation.apartment_id,
            apartment_code=reservation.apartment.code,
            task_date=task.task_date,
            guest_name=reservation.guest.full_name if reservation.guest else None,
            hour=_task_hour(reservation, task.task_type),
            status=task.status,
            notes=task.notes,
            completed_at=task.completed_at,
        )
        for task, reservation in rows
    ]
