from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from gs_pms.domain.models import Base


def make_engine(url: str = "sqlite:///./gs_pms.db"):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


def make_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine) -> None:
    Base.metadata.create_all(engine)
