"""Application configuration loaded cleanly from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Typed runtime settings for the DischargeSaathi backend."""

    model_config = SettingsConfigDict(
        env_file=_BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    DATABASE_URL: str = Field(
        default="sqlite:///./dischargesaathi.db",
        description="SQLAlchemy database connection URI (SQLite or PostgreSQL).",
    )
    SQL_ECHO: bool = Field(
        default=False,
        description="Enable SQLAlchemy SQL query logging when True.",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings instance."""
    return Settings()
