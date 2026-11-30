"""Database engine, session management, health probe, and SQLite/PostgreSQL setup."""

from collections.abc import Generator
import logging
from typing import Any

from sqlalchemy import Engine, event, text
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.core.config import get_settings

logger = logging.getLogger(__name__)
_engine: Engine | None = None


def normalize_database_url(database_url: str) -> str:
    """Normalize legacy postgres:// URLs to SQLAlchemy-compatible postgresql://."""
    stripped = database_url.strip()
    if stripped.startswith("postgres://"):
        return "postgresql://" + stripped[len("postgres://") :]
    return stripped


def is_sqlite_url(database_url: str) -> bool:
    """Return True when the connection URI targets SQLite."""
    return normalize_database_url(database_url).lower().startswith("sqlite")


def is_postgres_url(database_url: str) -> bool:
    """Return True when the connection URI targets PostgreSQL."""
    lowered = normalize_database_url(database_url).lower()
    return lowered.startswith("postgresql://") or lowered.startswith("postgresql+")


def _is_in_memory_sqlite(database_url: str) -> bool:
    return database_url in {"sqlite://", "sqlite:///:memory:"} or "mode=memory" in database_url


def build_engine_options(database_url: str, *, echo: bool = False) -> dict[str, Any]:
    """Return dialect-appropriate SQLAlchemy create_engine options for SQLite or PostgreSQL."""
    if is_sqlite_url(database_url):
        options: dict[str, Any] = {
            "echo": echo,
            "connect_args": {"check_same_thread": False},
        }
        if _is_in_memory_sqlite(database_url):
            options["poolclass"] = StaticPool
        return options

    if is_postgres_url(database_url):
        return {
            "echo": echo,
            "pool_pre_ping": True,
            "pool_size": 5,
            "max_overflow": 10,
        }

    return {
        "echo": echo,
        "pool_pre_ping": True,
    }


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
    url = normalize_database_url(database_url or settings.DATABASE_URL)
    use_echo = settings.SQL_ECHO if echo is None else echo

    engine_kwargs = build_engine_options(url, echo=use_echo)
    db_engine = create_engine(url, **engine_kwargs)
    if is_sqlite_url(url):
        _configure_sqlite_pragmas(db_engine, enable_wal=not _is_in_memory_sqlite(url))
    return db_engine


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


def check_db_health(session: Session) -> bool:
    """Run a lightweight SELECT 1 probe and return False cleanly on DB errors."""
    try:
        result = session.exec(text("SELECT 1")).scalar_one()
        return result == 1
    except Exception as exc:
        logger.warning("Database health probe failed: %s", type(exc).__name__)
        return False


def get_session() -> Generator[Session, None, None]:
    """Yield a per-request SQLModel database session."""
    with Session(get_engine()) as session:
        yield session
