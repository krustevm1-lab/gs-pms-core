"""Public, unauthenticated by design - this is the guest-facing /book flow.
Anyone can search availability and submit a request; nothing here writes a
live Reservation (see direct_booking.py's module docstring) or requires an
account. Approving/rejecting a request is a separate, protected router
(booking_requests.py).
"""

import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import ApartmentOut, BookingRequestOut, BookingRequestSubmitIn
from gs_pms.direct_booking import BookingRequestError, search_available_apartments, submit_booking_request
from gs_pms.domain.models import DirectBookingRequest

router = APIRouter(prefix="/book", tags=["booking"])


def booking_request_to_out(request: DirectBookingRequest) -> BookingRequestOut:
    return BookingRequestOut(
        id=request.id,
        apartment_id=request.apartment_id,
        apartment_code=request.apartment.code,
        check_in=request.check_in,
        check_out=request.check_out,
        guest_name=request.guest_name,
        guest_phone=request.guest_phone,
        guest_email=request.guest_email,
        notes=request.notes,
        status=request.status,
        resolved_reservation_id=request.resolved_reservation_id,
        created_at=request.created_at,
    )


@router.get("/availability", response_model=list[ApartmentOut])
def get_availability(
    check_in: datetime.date, check_out: datetime.date, session: Session = Depends(get_session)
):
    try:
        return search_available_apartments(session, check_in, check_out)
    except BookingRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/requests", response_model=BookingRequestOut, status_code=201)
def create_booking_request(
    payload: BookingRequestSubmitIn, session: Session = Depends(get_session)
) -> BookingRequestOut:
    try:
        request = submit_booking_request(
            session,
            apartment_id=payload.apartment_id,
            check_in=payload.check_in,
            check_out=payload.check_out,
            guest_name=payload.guest_name,
            guest_phone=payload.guest_phone,
            guest_email=payload.guest_email,
            notes=payload.notes,
        )
    except BookingRequestError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return booking_request_to_out(request)
