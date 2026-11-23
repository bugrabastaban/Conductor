"""Database engine and table initialization."""

from sqlalchemy import URL, Engine, create_engine

from conductor.db.models import Base


def make_engine(url: str | URL) -> Engine:
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def create_tables(engine: Engine) -> None:
    Base.metadata.create_all(engine)
