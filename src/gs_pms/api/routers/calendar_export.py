"""Public, unauthenticated by design - see ical_export.py's module docstring.

Booking.com and Airbnb fetch this URL directly from their own servers on a
schedule; they can't carry a session cookie or log in, so this can't sit
behind require_active_session like every other router. The `token` query
param (HMAC-verified) is what stands in for auth here.
"""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.domain.models import ChannelListing
from gs_pms.ical_export import build_channel_listing_calendar, verify_export_token

router = APIRouter(tags=["calendar-export"])


@router.get("/channel-listings/{listing_id}/calendar.ics")
def export_channel_listing_calendar(
    listing_id: str, token: str, session: Session = Depends(get_session)
) -> Response:
    listing = session.get(ChannelListing, listing_id)

    # Same 404 whether the listing doesn't exist or the token is wrong -
    # this endpoint has no session to know who's asking, so it shouldn't
    # confirm a valid listing_id exists to a caller with a bad token either.
    if listing is None or not verify_export_token(listing_id, token):
        raise HTTPException(status_code=404, detail="Not found.")

    ics_bytes = build_channel_listing_calendar(session, listing)

    return Response(content=ics_bytes, media_type="text/calendar; charset=utf-8")
