"""Public, secret-gated endpoint Beds24 posts booking events to - not a
staff-session route (Beds24's server can't hold one), same pattern as
housekeeping_cleaner.py's token-gated public routes. Verification here is a
static shared-secret header (Beds24 lets you attach a custom header when
configuring the webhook in its control panel; it doesn't sign the payload
itself, so there's no HMAC-over-body to check - see channel_manager/beds24.py's
module docstring for the source of that fact).

Every attempt gets a SyncRun row (job_type=BEDS24_WEBHOOK), the same
health-tracking pattern iCal/Gmail syncs already use, so a webhook that
stops arriving is visible on Sync Runs/Oversight rather than silent - this
is deliberately different from the existing SyncRuns, which are all
scheduler-triggered pulls; this is the first push-triggered one.
"""

from __future__ import annotations

import datetime
import hmac
import os

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.channel_manager.beds24 import parse_booking_webhook
from gs_pms.domain.enums import SyncJobType, SyncRunStatus
from gs_pms.domain.models import SyncRun
from gs_pms.importers.beds24_import import Beds24WebhookOutcome, apply_beds24_event

router = APIRouter(prefix="/webhooks/beds24", tags=["beds24"])


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _verify_secret(provided: str | None) -> bool:
    expected = os.environ.get("BEDS24_WEBHOOK_SECRET")
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided, expected)


@router.post("/bookings")
async def receive_booking_webhook(
    request: Request,
    x_beds24_secret: str | None = Header(default=None),
    session: Session = Depends(get_session),
) -> dict:
    started_at = _utcnow()

    if not _verify_secret(x_beds24_secret):
        raise HTTPException(status_code=401, detail="Invalid or missing webhook secret.")

    payload = await request.json()
    booking_id = (payload.get("booking") or {}).get("id")

    try:
        event = parse_booking_webhook(session, payload)
        result = apply_beds24_event(session, event)

        status = (
            SyncRunStatus.FAILED if result.outcome == Beds24WebhookOutcome.REJECTED else SyncRunStatus.SUCCESS
        )
        session.add(
            SyncRun(
                job_type=SyncJobType.BEDS24_WEBHOOK,
                target_label=str(booking_id) if booking_id is not None else None,
                status=status,
                summary=result.detail,
                started_at=started_at,
                finished_at=_utcnow(),
            )
        )
        session.commit()
    except Exception as exc:  # noqa: BLE001 - webhook must never bubble a 500 to Beds24's retry logic
        session.rollback()
        session.add(
            SyncRun(
                job_type=SyncJobType.BEDS24_WEBHOOK,
                target_label=None,
                status=SyncRunStatus.FAILED,
                summary="Unhandled error processing Beds24 webhook.",
                error_message=str(exc),
                started_at=started_at,
                finished_at=_utcnow(),
            )
        )
        session.commit()
        return {"received": True, "processed": False}

    return {"received": True, "processed": True, "outcome": result.outcome.value}
