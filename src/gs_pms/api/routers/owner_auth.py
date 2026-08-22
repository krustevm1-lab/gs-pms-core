"""Public by design - the owner portal's own login, structurally mirroring
api/routers/auth.py but against the Owner table and owner_auth.py's
separate session cookie. See owner_auth.py's module docstring for why this
isn't just a role on the existing User/auth system.
"""

import os

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.auth import verify_password
from gs_pms.api.deps import get_session
from gs_pms.api.owner_auth import (
    OWNER_SESSION_COOKIE_NAME,
    OWNER_SESSION_DURATION_SECONDS,
    create_owner_session_token,
    get_current_owner_id,
)
from gs_pms.domain.models import Owner

router = APIRouter(prefix="/owner", tags=["owner-auth"])

# Same cross-site cookie reasoning as api/routers/auth.py.
_CROSS_SITE_COOKIES = os.environ.get("GS_PMS_SECURE_COOKIES") == "1"
_COOKIE_KWARGS = (
    {"httponly": True, "samesite": "none", "secure": True}
    if _CROSS_SITE_COOKIES
    else {"httponly": True, "samesite": "lax", "secure": False}
)


class OwnerLoginIn(BaseModel):
    username: str
    password: str


class OwnerOut(BaseModel):
    id: str
    name: str


class OwnerSessionOut(BaseModel):
    authenticated: bool
    owner: OwnerOut | None = None


def _current_owner_out(request: Request, session: Session) -> OwnerOut | None:
    owner_id = get_current_owner_id(request)

    if owner_id is None:
        return None

    owner = session.get(Owner, owner_id)

    if owner is None or not owner.active:
        return None

    return OwnerOut(id=owner.id, name=owner.name)


@router.post("/login", response_model=OwnerSessionOut)
def owner_login(payload: OwnerLoginIn, response: Response, session: Session = Depends(get_session)):
    owner = session.execute(
        select(Owner).where(Owner.username == payload.username)
    ).scalar_one_or_none()

    if owner is None or owner.password_hash is None or not verify_password(payload.password, owner.password_hash):
        return OwnerSessionOut(authenticated=False)

    if not owner.active:
        return OwnerSessionOut(authenticated=False)

    response.set_cookie(
        key=OWNER_SESSION_COOKIE_NAME,
        value=create_owner_session_token(owner.id),
        max_age=OWNER_SESSION_DURATION_SECONDS,
        **_COOKIE_KWARGS,
    )

    return OwnerSessionOut(authenticated=True, owner=OwnerOut(id=owner.id, name=owner.name))


@router.post("/logout", response_model=OwnerSessionOut)
def owner_logout(response: Response):
    response.delete_cookie(OWNER_SESSION_COOKIE_NAME, **_COOKIE_KWARGS)
    return OwnerSessionOut(authenticated=False)


@router.get("/session", response_model=OwnerSessionOut)
def owner_session_endpoint(request: Request, session: Session = Depends(get_session)):
    owner_out = _current_owner_out(request, session)
    return OwnerSessionOut(authenticated=owner_out is not None, owner=owner_out)
