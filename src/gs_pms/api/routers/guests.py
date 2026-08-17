from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import GuestOut, GuestUpdateIn
from gs_pms.domain.models import Guest, Reservation

router = APIRouter(prefix="/guests", tags=["guests"])


@router.get("", response_model=list[GuestOut])
def list_guests(session: Session = Depends(get_session)) -> list[GuestOut]:
    stmt = (
        select(Guest, func.count(Reservation.id))
        .outerjoin(Reservation, Reservation.guest_id == Guest.id)
        .group_by(Guest.id)
        .order_by(Guest.full_name)
    )
    rows = session.execute(stmt).all()

    return [
        GuestOut(
            id=guest.id,
            full_name=guest.full_name,
            phone=guest.phone,
            email=guest.email,
            reservation_count=count,
        )
        for guest, count in rows
    ]


@router.patch("/{guest_id}", response_model=GuestOut)
def update_guest(
    guest_id: str, payload: GuestUpdateIn, session: Session = Depends(get_session)
) -> GuestOut:
    guest = session.get(Guest, guest_id)

    if guest is None:
        raise HTTPException(status_code=404, detail="Guest not found.")

    if payload.phone is not None:
        guest.phone = payload.phone or None
    if payload.email is not None:
        guest.email = payload.email or None

    session.commit()

    count = session.execute(
        select(func.count(Reservation.id)).where(Reservation.guest_id == guest.id)
    ).scalar_one()

    return GuestOut(
        id=guest.id, full_name=guest.full_name, phone=guest.phone, email=guest.email, reservation_count=count
    )
