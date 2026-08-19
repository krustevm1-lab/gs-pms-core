"""Public, unauthenticated by design - see calendar_export.py's module
docstring for the same reasoning. Cleaning staff open a bookmarked link
on their phone; they don't have accounts and shouldn't need one. The
`token` query param (HMAC-verified, see housekeeping.cleaner_token) is
what stands in for auth here - there's exactly one token for the whole
list, not one per reservation, since cleaners need to see every checkout
in one place.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import HousekeepingItemOut
from gs_pms.housekeeping import (
    list_housekeeping_items,
    mark_reservation_clean,
    mark_reservation_pending,
    verify_cleaner_token,
)

router = APIRouter(prefix="/housekeeping-cleaner", tags=["housekeeping-cleaner"])


def _require_token(token: str) -> None:
    if not verify_cleaner_token(token):
        raise HTTPException(status_code=404, detail="Not found.")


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
def list_for_cleaner(token: str, session: Session = Depends(get_session)) -> list[HousekeepingItemOut]:
    _require_token(token)
    return [_to_out(item) for item in list_housekeeping_items(session)]


@router.post("/{reservation_id}/mark-clean", response_model=HousekeepingItemOut)
def mark_clean_for_cleaner(
    reservation_id: str, token: str, session: Session = Depends(get_session)
) -> HousekeepingItemOut:
    _require_token(token)
    item = mark_reservation_clean(session, reservation_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Not found.")

    return _to_out(item)


@router.post("/{reservation_id}/mark-pending", response_model=HousekeepingItemOut)
def mark_pending_for_cleaner(
    reservation_id: str, token: str, session: Session = Depends(get_session)
) -> HousekeepingItemOut:
    _require_token(token)
    item = mark_reservation_pending(session, reservation_id)

    if item is None:
        raise HTTPException(status_code=404, detail="Not found.")

    return _to_out(item)
