"""Read-only Gmail access, deliberately scoped down.

Three things enforce "only used for the right reasons, nothing edited":
  1. SCOPES is gmail.readonly only - this app can never send, delete, label,
     or modify anything in the mailbox, at the OAuth level (Google enforces
     this - a readonly token literally cannot call a write endpoint).
  2. Search queries are fixed, named constants (KAMM_BOOKING_QUERY,
     AIRBNB_CONFIRMATION_QUERY) matching the exact sender/subject patterns
     confirmed against real emails - never an open-ended "search the inbox"
     capability. The only thing ever layered on top is a computed `after:`
     date bound (see airbnb_confirmation_query) to stop old, already-resolved
     confirmations from resurfacing - it can only narrow the fixed query in
     time, never change who or what it matches.
  3. The OAuth consent itself is never something this code (or Claude)
     completes on its own - see scripts/gmail_authorize.py. The first-run
     flow opens a real browser window; a human has to actually be there to
     log in and click Allow.
"""

from __future__ import annotations

import datetime
import os
from dataclasses import dataclass
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from gs_pms.db import PROJECT_ROOT

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

CLIENT_SECRET_PATH = PROJECT_ROOT / "client_secret.json"
TOKEN_PATH = PROJECT_ROOT / "gmail_token.json"

# Fixed, narrow queries - the only two things this integration ever looks
# for. Confirmed against real emails during development (2026-08-15).
KAMM_BOOKING_QUERY = 'from:booking.com "Нова резервация"'
AIRBNB_CONFIRMATION_QUERY = 'from:automated@airbnb.com subject:"Reservation confirmed"'

AIRBNB_CONFIRMATION_LOOKBACK_DAYS = 365


def airbnb_confirmation_query(now: datetime.datetime | None = None) -> str:
    """AIRBNB_CONFIRMATION_QUERY, bounded to roughly the last year of email.

    A real sync (2026-08-15) surfaced six confirmations for stays already
    completed in 2025 - still sitting in the inbox, matching the query, but
    nothing left to do about them. Gmail's `after:` filters by when the
    email was *received*, not any date in its content; since a confirmation
    is always sent at/near booking time, this reliably drops stale
    confirmations without changing what kind of email the query can ever
    match (still sender + subject only, just time-bounded).
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    since = now - datetime.timedelta(days=AIRBNB_CONFIRMATION_LOOKBACK_DAYS)
    return f'{AIRBNB_CONFIRMATION_QUERY} after:{since.strftime("%Y/%m/%d")}'


class GmailNotAuthorizedError(Exception):
    """Raised when there's no valid stored token yet.

    Run scripts/gmail_authorize.py interactively to fix this - that script,
    not this module, is where the human consent step happens.
    """


def _seed_token_from_env() -> None:
    """Materializes gmail_token.json from GS_PMS_GMAIL_TOKEN_JSON if the file
    isn't already there - the same ephemeral-filesystem problem SQLite had on
    Render's free tier (a redeploy wipes any file not baked into the image),
    solved the same way: keep the durable copy somewhere that survives a
    redeploy, then write it to disk at startup. The refresh_token inside it
    is long-lived, so load_credentials() can mint a fresh access_token below
    even though the seeded one is likely already expired by the time this
    runs - no new human consent needed on every deploy.
    """
    if TOKEN_PATH.exists():
        return

    raw = os.environ.get("GS_PMS_GMAIL_TOKEN_JSON")
    if raw:
        TOKEN_PATH.write_text(raw)


def load_credentials() -> Credentials:
    _seed_token_from_env()

    if not TOKEN_PATH.exists():
        raise GmailNotAuthorizedError(
            f"No {TOKEN_PATH.name} found. Run scripts/gmail_authorize.py first "
            "(needs a human to complete the Google consent screen)."
        )

    creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_PATH.write_text(creds.to_json())

    return creds


def get_gmail_service():
    creds = load_credentials()
    return build("gmail", "v1", credentials=creds)


def _extract_plain_text(payload: dict) -> str:
    import base64

    if payload.get("mimeType") == "text/plain" and "data" in payload.get("body", {}):
        return base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="replace")

    for part in payload.get("parts", []) or []:
        text = _extract_plain_text(part)
        if text:
            return text

    return ""


def _header(payload: dict, name: str) -> str | None:
    for header in payload.get("headers", []) or []:
        if header.get("name", "").lower() == name.lower():
            return header.get("value")
    return None


@dataclass(frozen=True)
class GmailMessage:
    subject: str
    body: str
    received_at: datetime.datetime


def fetch_messages(service, query: str, *, max_results: int = 20) -> list[GmailMessage]:
    """Runs one of the fixed queries above and returns subject/body/received_at.

    Read-only: messages.list + messages.get only, never modify/trash/send.
    received_at comes from Gmail's internalDate (ms since epoch, UTC) rather
    than parsing the Date header, since internalDate is server-assigned and
    not spoofable by the sender.
    """
    response = service.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
    message_ids = [m["id"] for m in response.get("messages", [])]

    messages = []
    for message_id in message_ids:
        full = service.users().messages().get(userId="me", id=message_id, format="full").execute()
        payload = full.get("payload", {})
        body = _extract_plain_text(payload)
        if not body:
            continue

        subject = _header(payload, "Subject") or ""
        received_at = datetime.datetime.fromtimestamp(
            int(full["internalDate"]) / 1000, tz=datetime.timezone.utc
        )

        messages.append(GmailMessage(subject=subject, body=body, received_at=received_at))

    return messages
