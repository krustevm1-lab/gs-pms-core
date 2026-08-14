from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import ApartmentOut
from gs_pms.domain.models import Apartment

router = APIRouter(prefix="/apartments", tags=["apartments"])


@router.get("", response_model=list[ApartmentOut])
def list_apartments(session: Session = Depends(get_session)) -> list[Apartment]:
    stmt = select(Apartment).options(selectinload(Apartment.organization)).order_by(Apartment.code)

    return list(session.execute(stmt).scalars().all())
