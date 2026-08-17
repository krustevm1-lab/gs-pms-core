"""Per-account session auth: bcrypt-hashed passwords, HMAC-signed session
cookie carrying the logged-in user's id ("user_id.expires_at.signature").

Two users exist today (see seed.py's seed_users): Manager and Admin, each
with their own password - real per-person accounts, not the single shared
password this replaced. require_auth/is_authenticated stay DB-free (they
only verify the token's signature and expiry); get_current_user_id (used
where the caller needs to know *who*, e.g. for the audit log) is the one
that resolves to a real user id, verified the same way.

A signed token alone can't be revoked once issued, though - it's valid
until it expires (up to SESSION_DURATION_SECONDS later) regardless of what
happens to the account in the meantime. The actual access-revocation gate
used on every protected route is api/deps.py's require_active_session,
which adds the one DB check this module deliberately avoids (User.active),
since instant revocation is impossible without it.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time

import bcrypt
from fastapi import HTTPException, Request

SESSION_COOKIE_NAME = "gs_pms_session"
SESSION_DURATION_SECONDS = 60 * 60 * 12


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()

    if not value:
        raise RuntimeError(f"{name} is not configured. Set it in .env.")

    return value


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain_password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(plain_password.encode(), password_hash.encode())


def _sign(payload: str) -> str:
    secret = _required_env("SESSION_SECRET")
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def create_session_token(user_id: str) -> str:
    expires_at = int(time.time()) + SESSION_DURATION_SECONDS
    payload = f"{user_id}.{expires_at}"
    return f"{payload}.{_sign(payload)}"


def _parse_session_token(token: str) -> str | None:
    """Returns the user_id if the token is validly signed and unexpired, else None."""
    parts = token.split(".")

    if len(parts) != 3:
        return None

    user_id, expires_text, signature = parts

    try:
        expires_at = int(expires_text)
    except ValueError:
        return None

    if expires_at <= int(time.time()):
        return None

    payload = f"{user_id}.{expires_text}"
    expected_signature = _sign(payload)

    if not hmac.compare_digest(signature, expected_signature):
        return None

    return user_id


def get_current_user_id(request: Request) -> str | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)

    if not token:
        return None

    return _parse_session_token(token)


def is_authenticated(request: Request) -> bool:
    return get_current_user_id(request) is not None


def require_auth(request: Request) -> None:
    if not is_authenticated(request):
        raise HTTPException(status_code=401, detail="Authentication required.")
