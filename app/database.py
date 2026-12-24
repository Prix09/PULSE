
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


settings = get_settings()

is_sqlite_database = settings.database_url.startswith("sqlite")

connection_options = (
    {"check_same_thread": False}
    if is_sqlite_database
    else {}
)


engine = create_engine(
    settings.database_url,
    connect_args=connection_options,
    echo=False,
    future=True,
)


if is_sqlite_database:

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    future=True,
)


class Base(DeclarativeBase):
    __table_args__ = {"extend_existing": True}


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    session = SessionLocal()

    try:
        yield session
        session.commit()

    except Exception:
        session.rollback()
        raise

    finally:
        session.close()
