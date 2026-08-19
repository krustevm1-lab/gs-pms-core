import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import HousekeepingCleanerLinkOut, HousekeepingItemOut, MarkCleanIn
from gs_pms.housekeeping import (
    cleaner_token,
    list_housekeeping_items,
    mark_reservation_clean,
    mark_reservation_pending,
)

router = APIRouter(prefix="/housekeeping", tags=["housekeeping"])


def _to_out(item) -> HousekeepingItemOut:
    return HousekeepingItemOut(
        reservation_id=item.reservation_id,
        apartment_id=item.apartment_id,
        apartment_code=item.apartment_code,
        check_out=item.check_out,
        guest_name=item.guest_name,
        status=item.status,
        notes=item.notes,
        completed_at=item.completed_at,
    )


@router.get("", response_model=list[HousekeepingItemOut])
def list_housekeeping(
    from_date: datetime.date | None = None,
    to_date: datetime.date | None = None,
    session: Session = Depends(get_session),
) -> list[HousekeepingItemOut]:
    items = list_housekeeping_items(session, from_date=from_date, to_date=to_date)
    return [_to_out(item) for item in items]


@router.get("/cleaner-link", response_model=HousekeepingCleanerLinkOut)
def get_cleaner_link() -> HousekeepingCleanerLinkOut:
    return HousekeepingCleanerLinkOut(token=cleaner_token())


@router.post("/{reservation_id}/mark-clean", response_model=HousekeepingItemOut)
def mark_clean(
    reservation_id: str, payload: MarkCleanIn, session: Session = Depends(get_session)
) -> HousekeepingItemOut:
    item = mark_reservation_clean(session, reservation_id, payload.notes)

    if item is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    return _to_out(item)


@router.post("/{reservation_id}/mark-pending", response_model=HousekeepingItemOut)
def mark_pending(reservation_id: str, session: Session = Depends(get_session)) -> HousekeepingItemOut:
    item = mark_reservation_pending(session, reservation_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Reservation not found.")

    return _to_out(item)
