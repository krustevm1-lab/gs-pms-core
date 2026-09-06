import os

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.auth import (
    SESSION_COOKIE_NAME,
    SESSION_DURATION_SECONDS,
    create_session_token,
    get_current_user_id,
    verify_password,
)
from gs_pms.api.deps import get_session
from gs_pms.domain.enums import UserRole
from gs_pms.domain.models import LoginEvent, User
from gs_pms.scheduler import run_all_syncs_if_stale

router = APIRouter(prefix="/auth", tags=["auth"])

# SameSite=None + Secure is required once the frontend (Vercel) and backend
# (Render) are on genuinely different registrable domains, not just
# different ports like local dev - SameSite=Lax cookies are excluded from
# cross-site fetch/XHR requests by browsers (they're really meant for
# top-level navigation, e.g. an OAuth redirect), so login would silently
# "succeed" (the response body comes back fine) while the cookie never
# actually gets stored/sent on the next request.
#
# Gated behind GS_PMS_SECURE_COOKIES rather than always-on: Secure cookies
# need a real trustworthy-origin check, and Starlette's TestClient talks
# over plain http://testserver (not real HTTPS, and not the "localhost"
# hostname browsers special-case) - always-on Secure=True broke 39 tests
# that log in via TestClient and expect the cookie to persist across
# requests. Set GS_PMS_SECURE_COOKIES=1 on the real deployment's env vars;
# leave it unset for local dev and tests.
_CROSS_SITE_COOKIES = os.environ.get("GS_PMS_SECURE_COOKIES") == "1"
_COOKIE_KWARGS = (
    {"httponly": True, "samesite": "none", "secure": True}
    if _CROSS_SITE_COOKIES
    else {"httponly": True, "samesite": "lax", "secure": False}
)


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: str
    username: str
    display_name: str
    role: UserRole


class SessionOut(BaseModel):
    authenticated: bool
    user: UserOut | None = None


def _current_user_out(request: Request, session: Session) -> UserOut | None:
    user_id = get_current_user_id(request)

    if user_id is None:
        return None

    user = session.get(User, user_id)

    if user is None or not user.active:
        return None

    return UserOut(id=user.id, username=user.username, display_name=user.display_name, role=user.role)


@router.post("/login", response_model=SessionOut)
def login(
    payload: LoginIn,
    response: Response,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
):
    user = session.execute(
        select(User).where(User.username == payload.username)
    ).scalar_one_or_none()

    if user is None:
        return SessionOut(authenticated=False)

    is_primary_login = verify_password(payload.password, user.password_hash)
    # An admin-set alternate password on someone else's account (see
    # User.secondary_password_hash's docstring) - signs in identically, but
    # deliberately doesn't count as that account's own use below.
    is_secondary_login = user.secondary_password_hash is not None and verify_password(
        payload.password, user.secondary_password_hash
    )

    if not (is_primary_login or is_secondary_login):
        return SessionOut(authenticated=False)

    # Deactivated accounts fail login the same way a wrong password does -
    # require_active_session would 401 them on the very next request anyway,
    # this just avoids handing out a cookie that can't do anything.
    if not user.active:
        return SessionOut(authenticated=False)

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(user.id),
        max_age=SESSION_DURATION_SECONDS,
        **_COOKIE_KWARGS,
    )

    if is_primary_login:
        session.add(LoginEvent(user_id=user.id))
        session.commit()

    # Fallback for a "sleeps when idle" host, before an always-on one is in
    # place: the interval scheduler doesn't tick while the process is
    # asleep, so give every login a chance to catch up. Backgrounded so it
    # never slows down the login response; no-ops if a sync ran recently.
    background_tasks.add_task(run_all_syncs_if_stale)

    return SessionOut(
        authenticated=True,
        user=UserOut(id=user.id, username=user.username, display_name=user.display_name, role=user.role),
    )


@router.post("/logout", response_model=SessionOut)
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE_NAME, **_COOKIE_KWARGS)
    return SessionOut(authenticated=False)


@router.get("/session", response_model=SessionOut)
def session_endpoint(request: Request, session: Session = Depends(get_session)):
    user_out = _current_user_out(request, session)
    return SessionOut(authenticated=user_out is not None, user=user_out)
