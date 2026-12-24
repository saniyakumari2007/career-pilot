"""Database engine, transactional session scope, and idempotent initialization."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker

from app.config.defaults import DEFAULT_USER_PROFILE
from app.config.settings import Settings, get_settings
from app.database.base import Base
from app.database.migrations import (
    ensure_m3_columns,
    ensure_m3_phase6_tables,
    ensure_m4_columns,
    ensure_m5_columns,
    ensure_m6_columns,
    ensure_m7_columns,
    ensure_m8_tables,
    ensure_m9_tables,
)
from app.database.models import SystemState, UserProfile

_ENGINE_CACHE: dict[str, Engine] = {}
_SESSION_FACTORY_CACHE: dict[str, sessionmaker[Session]] = {}


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    """Create parent directory for file-backed SQLite URLs if missing."""
    if not database_url.startswith("sqlite:///") or database_url == "sqlite:///:memory:":
        return
    raw_path = database_url.removeprefix("sqlite:///")
    if raw_path:
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


def _attach_sqlite_pragmas(engine: Engine) -> None:
    """Enable foreign key enforcement and WAL durability on SQLite connections."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.close()


def create_db_engine(database_url: str | None = None, echo: bool = False) -> Engine:
    """Create (or retrieve cached) SQLAlchemy engine for the configured URL."""
    url = database_url or get_settings().database_url
    if url in _ENGINE_CACHE:
        return _ENGINE_CACHE[url]

    _ensure_sqlite_parent_dir(url)
    connect_args: dict[str, Any] = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        url,
        echo=echo,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    if engine.dialect.name == "sqlite":
        _attach_sqlite_pragmas(engine)

    _ENGINE_CACHE[url] = engine
    _SESSION_FACTORY_CACHE[url] = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    return engine


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    url = database_url or get_settings().database_url
    if url not in _SESSION_FACTORY_CACHE:
        create_db_engine(url)
    return _SESSION_FACTORY_CACHE[url]


@contextmanager
def session_scope(database_url: str | None = None) -> Iterator[Session]:
    """Provide a transactional SQLAlchemy session with automatic commit/rollback."""
    factory = get_session_factory(database_url)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db(settings: Settings | None = None, database_url: str | None = None) -> list[str]:
    """Create missing tables and seed default user profile & system flags idempotently.

    Returns the list of table names verified in the database.
    """
    cfg = settings or get_settings()
    url = database_url or cfg.database_url
    engine = create_db_engine(url, echo=cfg.app_debug)
    Base.metadata.create_all(bind=engine)
    ensure_m3_columns(engine)
    ensure_m3_phase6_tables(engine)
    ensure_m4_columns(engine)
    ensure_m5_columns(engine)
    ensure_m6_columns(engine)
    ensure_m7_columns(engine)
    ensure_m8_tables(engine)
    ensure_m9_tables(engine)

    with session_scope(url) as session:
        existing_profile = session.get(UserProfile, "default")
        if existing_profile is None:
            session.add(UserProfile(id="default", **DEFAULT_USER_PROFILE))

        default_flags = {
            "system_paused": "true" if cfg.system_paused_default else "false",
            "schema_version": "0.1.0",
            "milestone": "M1",
        }
        for key, value in default_flags.items():
            if session.get(SystemState, key) is None:
                session.add(SystemState(key=key, value=value))

    inspector = inspect(engine)
    return sorted(inspector.get_table_names())


def dispose_engines() -> None:
    """Dispose cached engines cleanly (used during shutdown and tests)."""
    for engine in _ENGINE_CACHE.values():
        engine.dispose()
    _ENGINE_CACHE.clear()
    _SESSION_FACTORY_CACHE.clear()
