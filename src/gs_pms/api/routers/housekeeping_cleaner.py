"""Public, unauthenticated by design - see calendar_export.py's module
docstring for the same reasoning. Cleaning staff open a bookmarked link
on their phone; they don't have accounts and shouldn't need one. The
`token` query param (HMAC-verified, see housekeeping.cleaner_token) is
what stands in for auth here - there's exactly one token for the whole
list, not one per reservation, since cleaners need to see every task in
one place.
"""

import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import CleaningTaskItemOut
from gs_pms.domain.enums import CleaningTaskType
from gs_pms.housekeeping import list_cleaning_tasks, mark_task_clean, mark_task_pending, verify_cleaner_token

router = APIRouter(prefix="/housekeeping-cleaner", tags=["housekeeping-cleaner"])


def _require_token(token: str) -> None:
    if not verify_cleaner_token(token):
        raise HTTPException(status_code=404, detail="Not found.")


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
def list_for_cleaner(
    token: str, date: datetime.date, session: Session = Depends(get_session)
) -> list[CleaningTaskItemOut]:
    _require_token(token)
    items = list_cleaning_tasks(session, from_date=date, to_date=date)
    return [_to_out(item) for item in items]


@router.post("/{reservation_id}/{task_type}/mark-clean", response_model=CleaningTaskItemOut)
def mark_clean_for_cleaner(
    reservation_id: str, task_type: CleaningTaskType, token: str, session: Session = Depends(get_session)
) -> CleaningTaskItemOut:
    _require_token(token)
    item = mark_task_clean(session, reservation_id, task_type)

    if item is None:
        raise HTTPException(status_code=404, detail="Not found.")

    return _to_out(item)


@router.post("/{reservation_id}/{task_type}/mark-pending", response_model=CleaningTaskItemOut)
def mark_pending_for_cleaner(
    reservation_id: str, task_type: CleaningTaskType, token: str, session: Session = Depends(get_session)
) -> CleaningTaskItemOut:
    _require_token(token)
    item = mark_task_pending(session, reservation_id, task_type)

    if item is None:
        raise HTTPException(status_code=404, detail="Not found.")

    return _to_out(item)
