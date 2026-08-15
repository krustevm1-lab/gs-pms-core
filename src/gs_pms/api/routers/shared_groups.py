from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import (
    FeedSyncOut,
    SharedInventoryGroupOut,
    SharedInventoryGroupUpdateIn,
)
from gs_pms.domain.models import SharedInventoryGroup
from gs_pms.importers.ical import IcalFetchError, fetch_ical_feed
from gs_pms.importers.shared_ical import sync_shared_ical_feed

router = APIRouter(prefix="/shared-groups", tags=["shared-groups"])


def _to_out(group: SharedInventoryGroup) -> SharedInventoryGroupOut:
    return SharedInventoryGroupOut(
        id=group.id,
        code=group.code,
        channel=group.channel,
        feed_url=group.feed_url,
        active=group.active,
        apartment_codes=[a.code for a in group.apartments],
    )


@router.get("", response_model=list[SharedInventoryGroupOut])
def list_shared_groups(session: Session = Depends(get_session)) -> list[SharedInventoryGroupOut]:
    stmt = select(SharedInventoryGroup).options(selectinload(SharedInventoryGroup.apartments))
    groups = session.execute(stmt).scalars().all()

    return [_to_out(group) for group in groups]


@router.patch("/{group_id}", response_model=SharedInventoryGroupOut)
def update_shared_group(
    group_id: str, payload: SharedInventoryGroupUpdateIn, session: Session = Depends(get_session)
) -> SharedInventoryGroupOut:
    group = session.get(SharedInventoryGroup, group_id)

    if group is None:
        raise HTTPException(status_code=404, detail="Shared inventory group not found.")

    if payload.feed_url is not None:
        group.feed_url = payload.feed_url
    if payload.active is not None:
        group.active = payload.active

    session.commit()

    return _to_out(group)


@router.post("/{group_id}/sync", response_model=FeedSyncOut)
def sync_shared_group(group_id: str, session: Session = Depends(get_session)) -> FeedSyncOut:
    group = session.get(SharedInventoryGroup, group_id)

    if group is None:
        raise HTTPException(status_code=404, detail="Shared inventory group not found.")

    if not group.feed_url:
        raise HTTPException(status_code=400, detail="This group has no feed URL configured.")

    try:
        ics_text = fetch_ical_feed(group.feed_url)
    except IcalFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    result = sync_shared_ical_feed(session, group, ics_text)
    session.commit()

    return FeedSyncOut(
        events_seen=result.events_seen,
        created=result.created,
        updated=result.updated,
        cancelled=result.cancelled,
        unchanged=result.unchanged,
        removed_from_queue=result.removed_from_queue,
        skipped=result.skipped,
        warnings=result.warnings,
    )
