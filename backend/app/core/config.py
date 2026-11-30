"""Application configuration loaded cleanly from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator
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
    ALLOWED_ORIGINS: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        description="Comma-separated strict CORS origins allowlist.",
    )

    GROQ_API_KEY: Optional[str] = Field(default=None, repr=False)
    GEMINI_API_KEY: Optional[str] = Field(default=None, repr=False)
    SARVAM_API_KEY: Optional[str] = Field(default=None, repr=False)
    OPENROUTER_API_KEY: Optional[str] = Field(default=None, repr=False)
    GEMINI_MODEL: str = Field(default="gemini-2.5-flash")
    GROQ_MODEL: str = Field(default="llama-3.3-70b-versatile")
    OPENROUTER_TEXT_MODEL: str = Field(default="meta-llama/llama-3.3-70b-instruct:free")
    AI_TIMEOUT_SECONDS: float = Field(default=12.0, ge=2.0, le=30.0)

    MAX_UPLOAD_MB: int = Field(default=10, ge=1, le=50)
    RATE_LIMIT_PER_MINUTE: int = Field(default=30, ge=1, le=600)
    TRUST_PROXY_HEADERS: bool = Field(
        default=False,
        description="Trust X-Forwarded-For when deployed behind a reverse proxy.",
    )

    @field_validator(
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "SARVAM_API_KEY",
        "OPENROUTER_API_KEY",
        mode="before",
    )
    @classmethod
    def _normalize_optional_secret(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned if cleaned else None

    @property
    def allowed_origins_list(self) -> list[str]:
        """Parse non-wildcard CORS origins safely from ALLOWED_ORIGINS."""
        origins = [
            origin.strip().rstrip("/")
            for origin in self.ALLOWED_ORIGINS.split(",")
            if origin.strip()
        ]
        # Never allow wildcard '*' when allow_credentials=True.
        return [origin for origin in origins if origin != "*"]

    def provider_status(self) -> dict[str, bool]:
        """Return safe boolean readiness flags for AI providers (never key values)."""
        return {
            "groq": bool(self.GROQ_API_KEY),
            "gemini": bool(self.GEMINI_API_KEY),
            "sarvam": bool(self.SARVAM_API_KEY),
            "openrouter": bool(self.OPENROUTER_API_KEY),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings instance."""
    return Settings()
