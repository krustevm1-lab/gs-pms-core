from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import (
    ChannelListingCreateIn,
    ChannelListingOut,
    ChannelListingUpdateIn,
    FeedSyncOut,
)
from gs_pms.domain.models import ChannelListing
from gs_pms.ical_export import export_token
from gs_pms.importers.ical import IcalFetchError, fetch_ical_feed, sync_ical_feed

router = APIRouter(prefix="/channel-listings", tags=["channel-listings"])


def _to_out(listing: ChannelListing) -> ChannelListingOut:
    return ChannelListingOut(
        id=listing.id,
        apartment_id=listing.apartment_id,
        apartment_code=listing.apartment.code,
        channel=listing.channel,
        external_listing_id=listing.external_listing_id,
        feed_url=listing.feed_url,
        active=listing.active,
        export_token=export_token(listing.id),
    )


@router.get("", response_model=list[ChannelListingOut])
def list_channel_listings(session: Session = Depends(get_session)) -> list[ChannelListingOut]:
    stmt = select(ChannelListing).options(selectinload(ChannelListing.apartment))
    listings = session.execute(stmt).scalars().all()

    return [_to_out(listing) for listing in listings]


@router.post("", response_model=ChannelListingOut, status_code=201)
def create_channel_listing(
    payload: ChannelListingCreateIn, session: Session = Depends(get_session)
) -> ChannelListingOut:
    listing = ChannelListing(
        apartment_id=payload.apartment_id,
        channel=payload.channel,
        external_listing_id=payload.external_listing_id,
        feed_url=payload.feed_url,
        active=payload.active,
    )
    session.add(listing)
    session.commit()

    return _to_out(listing)


@router.patch("/{listing_id}", response_model=ChannelListingOut)
def update_channel_listing(
    listing_id: str, payload: ChannelListingUpdateIn, session: Session = Depends(get_session)
) -> ChannelListingOut:
    listing = session.get(ChannelListing, listing_id)

    if listing is None:
        raise HTTPException(status_code=404, detail="Channel listing not found.")

    if payload.external_listing_id is not None:
        listing.external_listing_id = payload.external_listing_id
    if payload.feed_url is not None:
        listing.feed_url = payload.feed_url
    if payload.active is not None:
        listing.active = payload.active

    session.commit()

    return _to_out(listing)


@router.post("/{listing_id}/sync", response_model=FeedSyncOut)
def sync_channel_listing(
    listing_id: str, session: Session = Depends(get_session)
) -> FeedSyncOut:
    listing = session.get(ChannelListing, listing_id)

    if listing is None:
        raise HTTPException(status_code=404, detail="Channel listing not found.")

    if not listing.feed_url:
        raise HTTPException(status_code=400, detail="This listing has no feed URL configured.")

    try:
        ics_text = fetch_ical_feed(listing.feed_url)
    except IcalFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    result = sync_ical_feed(session, listing, ics_text)
    session.commit()

    return FeedSyncOut(
        events_seen=result.events_seen,
        created=result.created,
        updated=result.updated,
        cancelled=result.cancelled,
        unchanged=result.unchanged,
        skipped=result.skipped,
        warnings=result.warnings,
    )
