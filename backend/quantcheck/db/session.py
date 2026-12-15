"""Synchronous SQLAlchemy 2.0 engine, sessionmaker, and schema initialization."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from quantcheck.config import get_settings
from quantcheck.db.models import Base


def _normalize_database_url(database_url: str) -> str:
    if database_url.startswith("sqlite:///") and not database_url.startswith("sqlite+pysqlite:///"):
        return database_url.replace("sqlite:///", "sqlite+pysqlite:///", 1)
    if database_url.startswith("postgresql://"):
        return database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return database_url


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a configured SQLAlchemy 2.0 engine for PostgreSQL 16 or SQLite."""
    raw_url = database_url or get_settings().DATABASE_URL
    url = _normalize_database_url(raw_url)
    kwargs: dict[str, Any] = {"future": True}

    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url or url.endswith("sqlite+pysqlite://"):
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_pre_ping"] = True

    eng = create_engine(url, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


engine: Engine = create_db_engine()
SessionLocal: sessionmaker[Session] = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def configure_database(database_url: str) -> tuple[Engine, sessionmaker[Session]]:
    """Reconfigure module-level engine and SessionLocal (for runtime/tests)."""
    global engine, SessionLocal
    engine = create_db_engine(database_url)
    SessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    return engine, SessionLocal


def get_session_factory() -> sessionmaker[Session]:
    """Return the active sessionmaker (reflecting any configure_database call)."""
    return SessionLocal


def init_db(bind_engine: Engine | None = None) -> None:
    """Create all database tables if they do not exist."""
    target_engine = bind_engine or engine
    Base.metadata.create_all(bind=target_engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a synchronous SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
