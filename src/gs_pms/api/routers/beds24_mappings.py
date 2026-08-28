"""Admin-only management of which Beds24 property/room/unit fulfills which
physical apartment - see domain/models.py's Beds24RoomMapping docstring for
why beds24_unit_id can be null.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import (
    Beds24BackfillOut,
    Beds24HealthCheckOut,
    Beds24RoomMappingCreateIn,
    Beds24RoomMappingOut,
    Beds24RoomMappingUpdateIn,
)
from gs_pms.beds24_health import check_beds24_property_health
from gs_pms.channel_manager.beds24 import Beds24ApiError, Beds24AuthError, Beds24Client, parse_booking_webhook
from gs_pms.domain.models import Beds24RoomMapping
from gs_pms.importers.beds24_import import Beds24WebhookOutcome, apply_beds24_event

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


@router.post("/{mapping_id}/backfill", response_model=Beds24BackfillOut)
def backfill_mapping(mapping_id: str, session: Session = Depends(get_session)) -> Beds24BackfillOut:
    """One-time pull of a newly-connected property's current bookings.

    Needed because bookings pulled into Beds24 via its own "Import Existing
    Bookings" wizard never went through our webhook - from Beds24's side
    nothing "happened" for them, so there was never an event to push. Every
    booking after this point arrives normally via the webhook; this only
    covers the gap between "property imported" and "webhook connected".
    """
    mapping = session.get(Beds24RoomMapping, mapping_id)

    if mapping is None:
        raise HTTPException(status_code=404, detail="Mapping not found.")

    try:
        client = Beds24Client()
        bookings = client.get_bookings(mapping.beds24_property_id)
    except Beds24AuthError as exc:
        raise HTTPException(status_code=502, detail=f"Beds24 authentication failed: {exc}") from exc
    except Beds24ApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    # This property may have other rooms not mapped to this apartment (e.g.
    # a KAMM-style multi-room property) - only apply bookings for the exact
    # room this mapping covers.
    relevant = [b for b in bookings if b.get("roomId") == mapping.beds24_room_id]

    applied = queued = conflicts = rejected = 0
    for booking in relevant:
        event = parse_booking_webhook(session, {"booking": booking})
        result = apply_beds24_event(session, event)
        session.commit()

        if result.outcome == Beds24WebhookOutcome.APPLIED:
            applied += 1
        elif result.outcome == Beds24WebhookOutcome.QUEUED_FOR_REVIEW:
            queued += 1
        elif result.outcome == Beds24WebhookOutcome.CONFLICT:
            conflicts += 1
        else:
            rejected += 1

    return Beds24BackfillOut(
        bookings_seen=len(relevant),
        applied=applied,
        queued_for_review=queued,
        conflicts=conflicts,
        rejected=rejected,
    )


@router.post("/{mapping_id}/health-check", response_model=Beds24HealthCheckOut)
def health_check_mapping(mapping_id: str, session: Session = Depends(get_session)) -> Beds24HealthCheckOut:
    """On-demand version of the same check the scheduler runs once a day -
    lets someone confirm a property is fully caught up right now instead of
    waiting on the next scheduled run. Doesn't write a SyncRun row itself
    (unlike the scheduled version); this is a live look, not a logged
    attempt.
    """
    mapping = session.get(Beds24RoomMapping, mapping_id)

    if mapping is None:
        raise HTTPException(status_code=404, detail="Mapping not found.")

    try:
        result = check_beds24_property_health(session, mapping)
    except Beds24AuthError as exc:
        raise HTTPException(status_code=502, detail=f"Beds24 authentication failed: {exc}") from exc
    except Beds24ApiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return Beds24HealthCheckOut(
        apartment_code=mapping.apartment.code,
        bookings_checked=result.bookings_checked,
        missing=result.missing,
    )
