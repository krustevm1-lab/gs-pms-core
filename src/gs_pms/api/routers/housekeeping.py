import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import HousekeepingItemOut, MarkCleanIn
from gs_pms.domain.enums import CleaningStatus, ReservationStatus
from gs_pms.domain.models import CleaningTask, Reservation

router = APIRouter(prefix="/housekeeping", tags=["housekeeping"])

# How far back/forward the list looks by default. Wide enough to catch a
# checkout that slipped by without being marked, narrow enough that the
# list stays a working list, not a full reservation history.
DEFAULT_LOOKBACK_DAYS = 3
DEFAULT_LOOKAHEAD_DAYS = 14


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


@router.get("", response_model=list[HousekeepingItemOut])
def list_housekeeping(
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    session: Session = Depends(get_session),
) -> list[HousekeepingItemOut]:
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
            HousekeepingItemOut(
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


@router.post("/{reservation_id}/mark-clean", response_model=HousekeepingItemOut)
def mark_clean(
    reservation_id: str, payload: MarkCleanIn, session: Session = Depends(get_session)
) -> HousekeepingItemOut:
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    task = session.execute(
        select(CleaningTask).where(CleaningTask.reservation_id == reservation_id)
    ).scalar_one_or_none()

    if task is None:
        task = CleaningTask(reservation_id=reservation_id)
        session.add(task)

    task.status = CleaningStatus.DONE
    task.notes = payload.notes
    task.completed_at = _utcnow()
    session.commit()

    return HousekeepingItemOut(
        reservation_id=reservation.id,
        apartment_id=reservation.apartment_id,
        apartment_code=reservation.apartment.code,
        check_out=reservation.check_out,
        guest_name=reservation.guest.full_name if reservation.guest else None,
        status=task.status,
        notes=task.notes,
        completed_at=task.completed_at,
    )


@router.post("/{reservation_id}/mark-pending", response_model=HousekeepingItemOut)
def mark_pending(reservation_id: str, session: Session = Depends(get_session)) -> HousekeepingItemOut:
    reservation = session.get(Reservation, reservation_id)

    if reservation is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    task = session.execute(
        select(CleaningTask).where(CleaningTask.reservation_id == reservation_id)
    ).scalar_one_or_none()

    if task is not None:
        task.status = CleaningStatus.PENDING
        task.completed_at = None
        session.commit()

    return HousekeepingItemOut(
        reservation_id=reservation.id,
        apartment_id=reservation.apartment_id,
        apartment_code=reservation.apartment.code,
        check_out=reservation.check_out,
        guest_name=reservation.guest.full_name if reservation.guest else None,
        status=CleaningStatus.PENDING,
        notes=task.notes if task else None,
        completed_at=None,
    )
