"""Owner portal auth: deliberately a full parallel of api/auth.py, not a
shared module - separate cookie name, separate token, separate session
concept. An Owner is a fundamentally different kind of account (an
external party with a single-page, read-only view of just their own
data) from a staff User (Manager/Admin, full app access), so keeping the
two auth systems structurally independent means an owner session can
never be mistaken for staff access, or vice versa, even by accident.

Reuses hash_password/verify_password from api.auth (generic bcrypt
wrappers, no reason to duplicate those) but not _sign/create_session_token/
get_current_user_id - those are intentionally re-implemented here against
their own cookie name.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time

from fastapi import HTTPException, Request

OWNER_SESSION_COOKIE_NAME = "gs_pms_owner_session"
OWNER_SESSION_DURATION_SECONDS = 60 * 60 * 12


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()

    if not value:
        raise RuntimeError(f"{name} is not configured. Set it in .env.")

    return value


def _sign(payload: str) -> str:
    secret = _required_env("SESSION_SECRET")
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def create_owner_session_token(owner_id: str) -> str:
    expires_at = int(time.time()) + OWNER_SESSION_DURATION_SECONDS
    payload = f"{owner_id}.{expires_at}"
    return f"{payload}.{_sign(payload)}"


def _parse_owner_session_token(token: str) -> str | None:
    """Returns the owner_id if the token is validly signed and unexpired, else None."""
    parts = token.split(".")

    if len(parts) != 3:
        return None

    owner_id, expires_text, signature = parts

    try:
        expires_at = int(expires_text)
    except ValueError:
        return None

    if expires_at <= int(time.time()):
        return None

    payload = f"{owner_id}.{expires_text}"
    expected_signature = _sign(payload)

    if not hmac.compare_digest(signature, expected_signature):
        return None

    return owner_id


def get_current_owner_id(request: Request) -> str | None:
    token = request.cookies.get(OWNER_SESSION_COOKIE_NAME)

    if not token:
        return None

    return _parse_owner_session_token(token)


def is_owner_authenticated(request: Request) -> bool:
    return get_current_owner_id(request) is not None


def require_owner_auth(request: Request) -> None:
    if not is_owner_authenticated(request):
        raise HTTPException(status_code=401, detail="Authentication required.")
