"""Read-only Gmail access, deliberately scoped down.

Three things enforce "only used for the right reasons, nothing edited":
  1. SCOPES is gmail.readonly only - this app can never send, delete, label,
     or modify anything in the mailbox, at the OAuth level (Google enforces
     this - a readonly token literally cannot call a write endpoint).
  2. Search queries are fixed, named constants (KAMM_BOOKING_QUERY,
     AIRBNB_CONFIRMATION_QUERY) matching the exact sender/subject patterns
     confirmed against real emails - never an open-ended "search the inbox"
     capability. Nothing in this codebase constructs an arbitrary query.
  3. The OAuth consent itself is never something this code (or Claude)
     completes on its own - see scripts/gmail_authorize.py. The first-run
     flow opens a real browser window; a human has to actually be there to
     log in and click Allow.
"""

from __future__ import annotations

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


class GmailNotAuthorizedError(Exception):
    """Raised when there's no valid stored token yet.

    Run scripts/gmail_authorize.py interactively to fix this - that script,
    not this module, is where the human consent step happens.
    """


def load_credentials() -> Credentials:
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


def fetch_message_texts(service, query: str, *, max_results: int = 20) -> list[str]:
    """Runs one of the fixed queries above and returns plain-text bodies.

    Read-only: messages.list + messages.get only, never modify/trash/send.
    """
    response = service.users().messages().list(userId="me", q=query, maxResults=max_results).execute()
    message_ids = [m["id"] for m in response.get("messages", [])]

    texts = []
    for message_id in message_ids:
        full = service.users().messages().get(userId="me", id=message_id, format="full").execute()
        text = _extract_plain_text(full.get("payload", {}))
        if text:
            texts.append(text)

    return texts
