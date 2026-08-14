import hmac

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from gs_pms.api.auth import (
    SESSION_COOKIE_NAME,
    SESSION_DURATION_SECONDS,
    create_session_token,
    get_app_password,
    is_authenticated,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    password: str


class SessionOut(BaseModel):
    authenticated: bool


@router.post("/login", response_model=SessionOut)
def login(payload: LoginIn, response: Response):
    configured_password = get_app_password()

    if not hmac.compare_digest(payload.password, configured_password):
        return SessionOut(authenticated=False)

    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=create_session_token(),
        max_age=SESSION_DURATION_SECONDS,
        httponly=True,
        samesite="lax",
    )

    return SessionOut(authenticated=True)


@router.post("/logout", response_model=SessionOut)
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE_NAME)
    return SessionOut(authenticated=False)


@router.get("/session", response_model=SessionOut)
def session(request: Request):
    return SessionOut(authenticated=is_authenticated(request))
