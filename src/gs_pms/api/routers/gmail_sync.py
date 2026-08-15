"""Manual "sync now" endpoints for the two Gmail-based importers.

Mirrors the existing channel-listings/shared-groups sync-now pattern: an
operator triggers a fetch on demand rather than this running on a hidden
schedule. Gmail access itself stays exactly as scoped in gmail_client.py
(read-only, fixed queries only) - this router just wires that into the two
importers that already exist (kamm_import, airbnb_email_import).
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from gs_pms.api.deps import get_session
from gs_pms.api.schemas import GmailSyncOut
from gs_pms.gmail_client import (
    KAMM_BOOKING_QUERY,
    GmailNotAuthorizedError,
    airbnb_confirmation_query,
    fetch_messages,
    get_gmail_service,
)
from gs_pms.importers.airbnb_email_import import AirbnbImportStatus, process_airbnb_confirmation_email
from gs_pms.importers.kamm_import import KammImportStatus, process_kamm_booking_notification

router = APIRouter(prefix="/gmail", tags=["gmail"])


@router.post("/sync-kamm-notifications", response_model=GmailSyncOut)
def sync_kamm_notifications(session: Session = Depends(get_session)) -> GmailSyncOut:
    service = _service()
    messages = fetch_messages(service, KAMM_BOOKING_QUERY)

    queued = 0
    skipped = 0
    reasons: list[str] = []

    for message in messages:
        outcome = process_kamm_booking_notification(session, message.body)

        if outcome.status == KammImportStatus.QUEUED_FOR_REVIEW:
            queued += 1
        else:
            skipped += 1
            reasons.append(outcome.reason)

    session.commit()

    return GmailSyncOut(
        messages_seen=len(messages), queued_for_review=queued, skipped=skipped, reasons=reasons
    )


@router.post("/sync-airbnb-confirmations", response_model=GmailSyncOut)
def sync_airbnb_confirmations(session: Session = Depends(get_session)) -> GmailSyncOut:
    service = _service()
    messages = fetch_messages(service, airbnb_confirmation_query())

    enriched = 0
    queued = 0
    skipped = 0
    reasons: list[str] = []

    for message in messages:
        outcome = process_airbnb_confirmation_email(
            session, message.subject, message.body, message.received_at
        )

        if outcome.status == AirbnbImportStatus.ENRICHED:
            enriched += 1
        elif outcome.status == AirbnbImportStatus.QUEUED_FOR_REVIEW:
            queued += 1
            reasons.append(outcome.reason)
        else:
            skipped += 1
            reasons.append(outcome.reason)

    session.commit()

    return GmailSyncOut(
        messages_seen=len(messages),
        queued_for_review=queued,
        enriched=enriched,
        skipped=skipped,
        reasons=reasons,
    )


def _service():
    try:
        return get_gmail_service()
    except GmailNotAuthorizedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
