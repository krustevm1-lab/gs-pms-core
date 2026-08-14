"""Single shared-password session auth, mirroring gs-pms-frontend's scheme
(HMAC-signed "expiresAt.signature" cookie) for consistency across the two
projects. Not a real user/role system yet - just enough that the API and UI
aren't wide open to anyone on the network.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time

from fastapi import HTTPException, Request

SESSION_COOKIE_NAME = "gs_pms_session"
SESSION_DURATION_SECONDS = 60 * 60 * 12


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()

    if not value:
        raise RuntimeError(f"{name} is not configured. Set it in .env.")

    return value


def get_app_password() -> str:
    return _required_env("APP_PASSWORD")


def _sign(payload: str) -> str:
    secret = _required_env("SESSION_SECRET")
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def create_session_token() -> str:
    expires_at = int(time.time()) + SESSION_DURATION_SECONDS
    payload = str(expires_at)
    return f"{payload}.{_sign(payload)}"


def verify_session_token(token: str) -> bool:
    parts = token.split(".")

    if len(parts) != 2:
        return False

    expires_text, signature = parts

    try:
        expires_at = int(expires_text)
    except ValueError:
        return False

    if expires_at <= int(time.time()):
        return False

    expected_signature = _sign(expires_text)

    return hmac.compare_digest(signature, expected_signature)


def is_authenticated(request: Request) -> bool:
    token = request.cookies.get(SESSION_COOKIE_NAME)

    if not token:
        return False

    return verify_session_token(token)


def require_auth(request: Request) -> None:
    if not is_authenticated(request):
        raise HTTPException(status_code=401, detail="Authentication required.")
