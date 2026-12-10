from functools import lru_cache
from typing import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import DeclarativeBase, Session

from app.core.config import DATABASE_URL


class Base(DeclarativeBase):
    pass


@lru_cache(maxsize=1)
def create_database_engine() -> Engine:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL must be configured before creating an engine.")

    url = make_url(DATABASE_URL)
    if url.drivername in {"postgres", "postgresql", "postgresql+psycopg"}:
        url = url.set(drivername="postgresql+psycopg2")

    connect_args = {"check_same_thread": False} if url.get_backend_name() == "sqlite" else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def get_db() -> Generator[Session, None, None]:
    with Session(create_database_engine(), expire_on_commit=False) as session:
        yield session


def initialize_local_database() -> None:
    if not DATABASE_URL:
        return

    engine = create_database_engine()
    if engine.dialect.name == "sqlite":
        import app.models  # Register model metadata before local table creation.

        Base.metadata.create_all(engine)
