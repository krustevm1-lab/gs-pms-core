import pytest
from sqlalchemy.orm import Session

from gs_pms.db import init_db, make_engine, make_session_factory
from gs_pms.seed import seed_portfolio


@pytest.fixture()
def session() -> Session:
    engine = make_engine("sqlite:///:memory:")
    init_db(engine)

    factory = make_session_factory(engine)

    with factory() as db_session:
        yield db_session


@pytest.fixture()
def seeded_session(session: Session) -> Session:
    seed_portfolio(session)
    session.commit()

    return session
