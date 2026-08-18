from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import ApartmentOut, ApartmentUpdateIn
from gs_pms.domain.models import Apartment
from gs_pms.owners import get_or_create_owner

router = APIRouter(prefix="/apartments", tags=["apartments"])


@router.get("", response_model=list[ApartmentOut])
def list_apartments(session: Session = Depends(get_session)) -> list[Apartment]:
    stmt = (
        select(Apartment)
        .options(selectinload(Apartment.organization), selectinload(Apartment.owner))
        .order_by(Apartment.code)
    )

    return list(session.execute(stmt).scalars().all())


@router.patch("/{apartment_id}", response_model=ApartmentOut)
def update_apartment(
    apartment_id: str, payload: ApartmentUpdateIn, session: Session = Depends(get_session)
) -> Apartment:
    apartment = session.get(Apartment, apartment_id)

    if apartment is None:
        raise HTTPException(status_code=404, detail="Apartment not found.")

    fields_set = payload.model_fields_set
    if "description" in fields_set:
        apartment.description = payload.description
    if "nightly_price" in fields_set:
        apartment.nightly_price = payload.nightly_price
    if "currency" in fields_set:
        apartment.currency = payload.currency
    if "owner_name" in fields_set:
        owner_name = (payload.owner_name or "").strip()
        apartment.owner_id = get_or_create_owner(session, owner_name).id if owner_name else None

    session.commit()

    return apartment
