"""Operational dashboard summary: today's arrivals/departures/in-house, etc.

Uses the same [check_in, check_out) rule as everything else: a reservation
is "in house" on a given day if check_in <= day < check_out.
"""

from __future__ import annotations

import dataclasses
import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.domain.enums import ImportItemStatus, ReservationStatus
from gs_pms.domain.models import Reservation, UnmatchedImportItem

UPCOMING_WINDOW_DAYS = 7


@dataclasses.dataclass
class DashboardSummary:
    today: datetime.date
    arrivals_today: list[Reservation]
    departures_today: list[Reservation]
    in_house: list[Reservation]
    upcoming_arrivals: list[Reservation]
    active_reservation_count: int
    pending_kamm_review_count: int


def build_dashboard_summary(
    session: Session, *, today: datetime.date | None = None
) -> DashboardSummary:
    today = today or datetime.date.today()
    upcoming_until = today + datetime.timedelta(days=UPCOMING_WINDOW_DAYS)

    active_stmt = (
        select(Reservation)
        .where(Reservation.status == ReservationStatus.ACTIVE)
        .options(selectinload(Reservation.apartment))
    )
    active_reservations = session.execute(active_stmt).scalars().all()

    arrivals_today = [r for r in active_reservations if r.check_in == today]
    departures_today = [r for r in active_reservations if r.check_out == today]
    in_house = [r for r in active_reservations if r.check_in <= today < r.check_out]
    upcoming_arrivals = sorted(
        (r for r in active_reservations if today < r.check_in <= upcoming_until),
        key=lambda r: r.check_in,
    )

    pending_kamm_review_count = session.execute(
        select(UnmatchedImportItem).where(
            UnmatchedImportItem.status == ImportItemStatus.PENDING
        )
    ).scalars().all()

    return DashboardSummary(
        today=today,
        arrivals_today=sorted(arrivals_today, key=lambda r: r.apartment.code),
        departures_today=sorted(departures_today, key=lambda r: r.apartment.code),
        in_house=sorted(in_house, key=lambda r: r.apartment.code),
        upcoming_arrivals=upcoming_arrivals,
        active_reservation_count=len(active_reservations),
        pending_kamm_review_count=len(pending_kamm_review_count),
    )
