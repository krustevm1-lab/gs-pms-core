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
from gs_pms.domain.models import User
from gs_pms.scheduler import run_all_syncs_if_stale

router = APIRouter(prefix="/auth", tags=["auth"])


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

    if user is None:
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

    if user is None or not verify_password(payload.password, user.password_hash):
        return SessionOut(authenticated=False)

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(user.id),
        max_age=SESSION_DURATION_SECONDS,
        httponly=True,
        samesite="lax",
    )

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
    response.delete_cookie(SESSION_COOKIE_NAME)
    return SessionOut(authenticated=False)


@router.get("/session", response_model=SessionOut)
def session_endpoint(request: Request, session: Session = Depends(get_session)):
    user_out = _current_user_out(request, session)
    return SessionOut(authenticated=user_out is not None, user=user_out)
