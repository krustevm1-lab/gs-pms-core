import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from gs_pms.domain.models import Base

# Anchored to the project root (not the process cwd), so the dev DB always
# lands in the repo regardless of which directory a launcher runs uvicorn
# (or alembic) from.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATABASE_URL = f"sqlite:///{(PROJECT_ROOT / 'gs_pms.db').as_posix()}"


def get_database_url() -> str:
    return os.environ.get("GS_PMS_DATABASE_URL", DEFAULT_DATABASE_URL)


def make_engine(url: str | None = None):
    url = url or get_database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    # pool_pre_ping matters more now than it used to: webhook traffic (Beds24)
    # arrives sporadically, unlike request-driven traffic that keeps pooled
    # connections fresh - without this, a connection Neon silently closed
    # while idle surfaces as "SSL connection has been closed unexpectedly" on
    # the next use instead of being transparently reconnected.
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True)


def make_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine) -> None:
    """Create tables directly from the models - for tests only (fast,
    disposable databases). The real app database is managed by Alembic
    migrations instead (see run_migrations() in api/deps.py), since
    create_all only creates missing tables and never alters an existing one.
    """
    Base.metadata.create_all(engine)
