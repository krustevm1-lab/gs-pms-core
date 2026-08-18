from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_current_user, get_session
from gs_pms.api.routers.booking import booking_request_to_out
from gs_pms.api.routers.reservations import reservation_to_out
from gs_pms.api.schemas import BookingRequestOut, BookingRequestRejectIn, ReservationOut
from gs_pms.direct_booking import BookingRequestError, approve_booking_request, reject_booking_request
from gs_pms.domain.enums import BookingRequestStatus
from gs_pms.domain.models import DirectBookingRequest, User

router = APIRouter(prefix="/booking-requests", tags=["booking-requests"])


@router.get("", response_model=list[BookingRequestOut])
def list_booking_requests(session: Session = Depends(get_session)) -> list[BookingRequestOut]:
    stmt = (
        select(DirectBookingRequest)
        .options(selectinload(DirectBookingRequest.apartment))
        .where(DirectBookingRequest.status == BookingRequestStatus.PENDING)
        .order_by(DirectBookingRequest.created_at.desc())
    )
    requests = session.execute(stmt).scalars().all()

    return [booking_request_to_out(r) for r in requests]


@router.post("/{request_id}/approve", response_model=ReservationOut)
def approve_request(
    request_id: str,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ReservationOut:
    request = session.get(DirectBookingRequest, request_id)

    if request is None:
        raise HTTPException(status_code=404, detail="Booking request not found.")

    try:
        reservation = approve_booking_request(session, request, actor=current_user.display_name)
    except BookingRequestError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return reservation_to_out(reservation)


@router.post("/{request_id}/reject", response_model=BookingRequestOut)
def reject_request(
    request_id: str,
    payload: BookingRequestRejectIn,
    session: Session = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> BookingRequestOut:
    request = session.get(DirectBookingRequest, request_id)

    if request is None:
        raise HTTPException(status_code=404, detail="Booking request not found.")

    try:
        reject_booking_request(session, request, actor=current_user.display_name, reason=payload.reason)
    except BookingRequestError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return booking_request_to_out(request)
