import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import (
    CleaningTaskItemOut,
    HousekeepingCleanerLinkOut,
    MarkCleanIn,
)
from gs_pms.domain.enums import CleaningTaskType
from gs_pms.housekeeping import (
    cleaner_token,
    list_cleaning_tasks,
    list_recent_activity,
    mark_task_clean,
    mark_task_pending,
)

router = APIRouter(prefix="/housekeeping", tags=["housekeeping"])


def _to_out(item) -> CleaningTaskItemOut:
    return CleaningTaskItemOut(
        reservation_id=item.reservation_id,
        task_type=item.task_type,
        apartment_id=item.apartment_id,
        apartment_code=item.apartment_code,
        task_date=item.task_date,
        guest_name=item.guest_name,
        hour=item.hour,
        status=item.status,
        notes=item.notes,
        completed_at=item.completed_at,
    )


@router.get("", response_model=list[CleaningTaskItemOut])
def list_housekeeping(
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    session: Session = Depends(get_session),
) -> list[CleaningTaskItemOut]:
    items = list_cleaning_tasks(session, from_date=from_date, to_date=to_date)
    return [_to_out(item) for item in items]


@router.get("/activity", response_model=list[CleaningTaskItemOut])
def get_recent_activity(session: Session = Depends(get_session)) -> list[CleaningTaskItemOut]:
    items = list_recent_activity(session)
    return [_to_out(item) for item in items]


@router.get("/cleaner-link", response_model=HousekeepingCleanerLinkOut)
def get_cleaner_link() -> HousekeepingCleanerLinkOut:
    return HousekeepingCleanerLinkOut(token=cleaner_token())


@router.post("/{reservation_id}/{task_type}/mark-clean", response_model=CleaningTaskItemOut)
def mark_clean(
    reservation_id: str,
    task_type: CleaningTaskType,
    payload: MarkCleanIn,
    session: Session = Depends(get_session),
) -> CleaningTaskItemOut:
    item = mark_task_clean(session, reservation_id, task_type, payload.notes)

    if item is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    return _to_out(item)


@router.post("/{reservation_id}/{task_type}/mark-pending", response_model=CleaningTaskItemOut)
def mark_pending(
    reservation_id: str, task_type: CleaningTaskType, session: Session = Depends(get_session)
) -> CleaningTaskItemOut:
    item = mark_task_pending(session, reservation_id, task_type)

    if item is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    return _to_out(item)
