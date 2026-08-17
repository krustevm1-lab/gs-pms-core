from collections.abc import Generator

from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.api.auth import get_current_user_id
from gs_pms.db import PROJECT_ROOT, get_database_url, make_engine, make_session_factory
from gs_pms.domain.enums import UserRole
from gs_pms.domain.models import Organization, User
from gs_pms.seed import seed_portfolio, seed_users

_DATABASE_URL = get_database_url()

_engine = make_engine(_DATABASE_URL)
_session_factory = make_session_factory(_engine)


def get_session() -> Generator[Session, None, None]:
    with _session_factory() as session:
        yield session


def new_session() -> Session:
    """For callers outside the request lifecycle (the scheduler) that can't
    use the get_session Depends generator."""
    return _session_factory()


def get_current_user(request: Request, session: Session = Depends(get_session)) -> User:
    """Resolves the acting User - used by endpoints that record audit events,
    where require_auth's DB-free token check isn't enough (we need the
    actual display_name). A route using this already implies auth is
    required, so it doesn't need require_auth as a second dependency.
    """
    user_id = get_current_user_id(request)

    if user_id is None:
        raise HTTPException(status_code=401, detail="Authentication required.")

    user = session.get(User, user_id)

    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")

    return user


def require_role(*roles: UserRole):
    """Router-level dependency factory: 403s if the logged-in user's role
    isn't one of `roles`. Distinct from require_auth (DB-free, checks only
    that a valid session exists) - this needs the actual User row, so it's
    layered on top of require_auth rather than replacing it, keeping the
    cheap auth-only check as the first gate on every protected route.
    """

    def _check(request: Request, session: Session = Depends(get_session)) -> None:
        user = get_current_user(request, session)

        if user.role not in roles:
            raise HTTPException(status_code=403, detail="You don't have access to this.")

    return _check


def run_migrations() -> None:
    """Brings the database up to the latest schema via Alembic, in place -
    replaces the old Base.metadata.create_all() call, which only created
    missing tables and silently did nothing on an actual schema change to
    an existing table (the exact bug that motivated adding Alembic)."""
    cfg = AlembicConfig(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _DATABASE_URL)
    command.upgrade(cfg, "head")


def init_and_seed_if_empty() -> None:
    run_migrations()

    with _session_factory() as session:
        has_data = session.execute(select(Organization)).first() is not None

        if not has_data:
            seed_portfolio(session)
            session.commit()

        # Separate check from the portfolio seed above: the real dev/prod
        # database already has Organizations from before this feature
        # existed, so gating user creation on the same "has_data" flag
        # would mean it never runs there. Users get their own empty check.
        has_users = session.execute(select(User)).first() is not None

        if not has_users:
            seed_users(session)
            session.commit()
