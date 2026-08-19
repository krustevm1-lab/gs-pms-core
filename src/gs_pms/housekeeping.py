"""Housekeeping: the checkout-to-clean list, plus the token that gates the
public cleaner view (housekeeping_cleaner router) - HMAC-derived from
SESSION_SECRET, same technique as ical_export.py's per-listing export
tokens, except there's exactly one of these (the cleaner list isn't
scoped to a single resource), so it signs a fixed constant instead of a
row id. Business logic lives here, not in the routers, since two routers
now share it: the authenticated Manager/Admin view and the public,
token-gated cleaner view.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import hmac
import os

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.domain.enums import CleaningStatus, ReservationStatus
from gs_pms.domain.models import CleaningTask, Reservation

# How far back/forward the list looks by default. Wide enough to catch a
# checkout that slipped by without being marked, narrow enough that the
# list stays a working list, not a full reservation history.
DEFAULT_LOOKBACK_DAYS = 3
DEFAULT_LOOKAHEAD_DAYS = 14

_CLEANER_TOKEN_MESSAGE = b"housekeeping-cleaner"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def cleaner_token() -> str:
    secret = os.environ.get("SESSION_SECRET", "")
    return hmac.new(secret.encode(), _CLEANER_TOKEN_MESSAGE, hashlib.sha256).hexdigest()


def verify_cleaner_token(token: str) -> bool:
    return hmac.compare_digest(cleaner_token(), token)


@dataclasses.dataclass
class HousekeepingItem:
    reservation_id: str
    apartment_id: str
    apartment_code: str
    check_out: datetime.date
    guest_name: str | None
    status: CleaningStatus
    notes: str | None
    completed_at: datetime.datetime | None


def list_housekeeping_items(
    session: Session,
    *,
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
) -> list[HousekeepingItem]:
    today = _utcnow().date()
    from_date = from_date or today - datetime.timedelta(days=DEFAULT_LOOKBACK_DAYS)
    to_date = to_date or today + datetime.timedelta(days=DEFAULT_LOOKAHEAD_DAYS)

    stmt = (
        select(Reservation)
        .options(selectinload(Reservation.apartment), selectinload(Reservation.guest))
        .where(
            Reservation.status == ReservationStatus.ACTIVE,
            Reservation.check_out >= from_date,
            Reservation.check_out <= to_date,
        )
        .order_by(Reservation.check_out)
    )
    reservations = session.execute(stmt).scalars().all()

    tasks_by_reservation = {
        task.reservation_id: task
        for task in session.execute(
            select(CleaningTask).where(
                CleaningTask.reservation_id.in_([r.id for r in reservations])
            )
        ).scalars()
    }

    items = []
    for reservation in reservations:
        task = tasks_by_reservation.get(reservation.id)
        items.append(
            HousekeepingItem(
                reservation_id=reservation.id,
                apartment_id=reservation.apartment_id,
                apartment_code=reservation.apartment.code,
                check_out=reservation.check_out,
                guest_name=reservation.guest.full_name if reservation.guest else None,
                status=task.status if task else CleaningStatus.PENDING,
                notes=task.notes if task else None,
                completed_at=task.completed_at if task else None,
            )
        )

    return items


def mark_reservation_clean(
    session: Session, reservation_id: str, notes: str | None = None
) -> HousekeepingItem | None:
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        return None

    task = session.execute(
        select(CleaningTask).where(CleaningTask.reservation_id == reservation_id)
    ).scalar_one_or_none()

    if task is None:
        task = CleaningTask(reservation_id=reservation_id)
        session.add(task)

    task.status = CleaningStatus.DONE
    task.notes = notes
    task.completed_at = _utcnow()
    session.commit()

    return HousekeepingItem(
        reservation_id=reservation.id,
        apartment_id=reservation.apartment_id,
        apartment_code=reservation.apartment.code,
        check_out=reservation.check_out,
        guest_name=reservation.guest.full_name if reservation.guest else None,
        status=task.status,
        notes=task.notes,
        completed_at=task.completed_at,
    )


def mark_reservation_pending(session: Session, reservation_id: str) -> HousekeepingItem | None:
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        return None

    task = session.execute(
        select(CleaningTask).where(CleaningTask.reservation_id == reservation_id)
    ).scalar_one_or_none()

    if task is not None:
        task.status = CleaningStatus.PENDING
        task.completed_at = None
        session.commit()

    return HousekeepingItem(
        reservation_id=reservation.id,
        apartment_id=reservation.apartment_id,
        apartment_code=reservation.apartment.code,
        check_out=reservation.check_out,
        guest_name=reservation.guest.full_name if reservation.guest else None,
        status=CleaningStatus.PENDING,
        notes=task.notes if task else None,
        completed_at=None,
    )
