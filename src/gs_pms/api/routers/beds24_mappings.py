"""Admin-only management of which Beds24 property/room/unit fulfills which
physical apartment - see domain/models.py's Beds24RoomMapping docstring for
why beds24_unit_id can be null.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import Beds24RoomMappingCreateIn, Beds24RoomMappingOut, Beds24RoomMappingUpdateIn
from gs_pms.domain.models import Beds24RoomMapping

router = APIRouter(prefix="/beds24-mappings", tags=["beds24"])


def _to_out(mapping: Beds24RoomMapping) -> Beds24RoomMappingOut:
    return Beds24RoomMappingOut(
        id=mapping.id,
        apartment_id=mapping.apartment_id,
        apartment_code=mapping.apartment.code,
        beds24_property_id=mapping.beds24_property_id,
        beds24_room_id=mapping.beds24_room_id,
        beds24_unit_id=mapping.beds24_unit_id,
        active=mapping.active,
    )


@router.get("", response_model=list[Beds24RoomMappingOut])
def list_mappings(session: Session = Depends(get_session)) -> list[Beds24RoomMappingOut]:
    stmt = select(Beds24RoomMapping).options(selectinload(Beds24RoomMapping.apartment))
    mappings = session.execute(stmt).scalars().all()

    return [_to_out(m) for m in mappings]


@router.post("", response_model=Beds24RoomMappingOut, status_code=201)
def create_mapping(
    payload: Beds24RoomMappingCreateIn, session: Session = Depends(get_session)
) -> Beds24RoomMappingOut:
    existing = session.execute(
        select(Beds24RoomMapping).where(Beds24RoomMapping.apartment_id == payload.apartment_id)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=409, detail="This apartment already has a Beds24 mapping - update it instead."
        )

    mapping = Beds24RoomMapping(
        apartment_id=payload.apartment_id,
        beds24_property_id=payload.beds24_property_id,
        beds24_room_id=payload.beds24_room_id,
        beds24_unit_id=payload.beds24_unit_id,
        active=payload.active,
    )
    session.add(mapping)
    session.commit()

    return _to_out(mapping)


@router.patch("/{mapping_id}", response_model=Beds24RoomMappingOut)
def update_mapping(
    mapping_id: str, payload: Beds24RoomMappingUpdateIn, session: Session = Depends(get_session)
) -> Beds24RoomMappingOut:
    mapping = session.get(Beds24RoomMapping, mapping_id)

    if mapping is None:
        raise HTTPException(status_code=404, detail="Mapping not found.")

    fields = payload.model_fields_set
    if "beds24_property_id" in fields:
        mapping.beds24_property_id = payload.beds24_property_id
    if "beds24_room_id" in fields:
        mapping.beds24_room_id = payload.beds24_room_id
    if "beds24_unit_id" in fields:
        mapping.beds24_unit_id = payload.beds24_unit_id
    if "active" in fields:
        mapping.active = payload.active

    session.commit()

    return _to_out(mapping)
