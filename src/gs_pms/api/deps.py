from collections.abc import Generator

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.db import PROJECT_ROOT, get_database_url, make_engine, make_session_factory
from gs_pms.domain.models import Organization
from gs_pms.seed import seed_portfolio

_DATABASE_URL = get_database_url()

_engine = make_engine(_DATABASE_URL)
_session_factory = make_session_factory(_engine)


def get_session() -> Generator[Session, None, None]:
    with _session_factory() as session:
        yield session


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
