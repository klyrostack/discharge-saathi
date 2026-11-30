"""Database engine, session management, and SQLite/PostgreSQL setup."""

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, event
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.core.config import get_settings

_engine: Engine | None = None


def _is_sqlite(database_url: str) -> bool:
    return database_url.startswith("sqlite")


def _is_in_memory_sqlite(database_url: str) -> bool:
    return database_url in {"sqlite://", "sqlite:///:memory:"} or "mode=memory" in database_url


def _configure_sqlite_pragmas(db_engine: Engine, *, enable_wal: bool) -> None:
    """Enforce foreign keys, lock timeout, and WAL concurrency on SQLite connections."""

    @event.listens_for(db_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            if enable_wal:
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.fetchone()
        finally:
            cursor.close()


def create_db_engine(database_url: str | None = None, *, echo: bool | None = None) -> Engine:
    """Create a configured SQLAlchemy engine for SQLite or PostgreSQL."""
    settings = get_settings()
    url = database_url or settings.DATABASE_URL
    use_echo = settings.SQL_ECHO if echo is None else echo

    if _is_sqlite(url):
        is_memory = _is_in_memory_sqlite(url)
        engine_kwargs: dict[str, Any] = {
            "echo": use_echo,
            "connect_args": {"check_same_thread": False},
        }
        if is_memory:
            engine_kwargs["poolclass"] = StaticPool
        db_engine = create_engine(url, **engine_kwargs)
        _configure_sqlite_pragmas(db_engine, enable_wal=not is_memory)
        return db_engine

    return create_engine(
        url,
        echo=use_echo,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
    )


def get_engine() -> Engine:
    """Return the singleton database engine initialized from Settings."""
    global _engine
    if _engine is None:
        _engine = create_db_engine()
    return _engine


def reset_engine() -> None:
    """Dispose and clear the cached engine and settings (primarily for isolated tests)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None
    get_settings.cache_clear()


def init_db(db_engine: Engine | None = None) -> Engine:
    """Create all database tables if they do not exist."""
    import app.db.models  # noqa: F401  # Ensure all SQLModel tables are registered.

    target_engine = db_engine or get_engine()
    SQLModel.metadata.create_all(target_engine)
    return target_engine


def get_session() -> Generator[Session, None, None]:
    """Yield a per-request SQLModel database session."""
    with Session(get_engine()) as session:
        yield session
