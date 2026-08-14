import os
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from gs_pms.db import init_db, make_engine, make_session_factory
from gs_pms.domain.models import Organization
from gs_pms.seed import seed_portfolio

# Anchored to the project root (not the process cwd), so the dev DB always
# lands in the repo regardless of which directory a launcher runs uvicorn from.
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DATABASE_URL = f"sqlite:///{(_PROJECT_ROOT / 'gs_pms.db').as_posix()}"

_DATABASE_URL = os.environ.get("GS_PMS_DATABASE_URL", _DEFAULT_DATABASE_URL)

_engine = make_engine(_DATABASE_URL)
_session_factory = make_session_factory(_engine)


def get_session() -> Generator[Session, None, None]:
    with _session_factory() as session:
        yield session


def init_and_seed_if_empty() -> None:
    init_db(_engine)

    with _session_factory() as session:
        has_data = session.execute(select(Organization)).first() is not None

        if not has_data:
            seed_portfolio(session)
            session.commit()
