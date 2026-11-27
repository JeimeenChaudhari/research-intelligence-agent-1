"""Application configuration via Pydantic Settings."""

import json
from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application settings loaded from environment variables.

    Sensitive fields use SecretStr so they are masked in logs and reprs.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application identity
    app_name: str = "Research Intelligence Agent"
    app_version: str = "0.1.0"
    environment: Literal["development", "production", "test"] = "development"

    # Security & CORS
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    # Database (configured in Phase 2)
    database_url: SecretStr = SecretStr("")

    # LLM configuration (used in Phase 4+)
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-2.0-flash"
    gemini_temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    gemini_max_retries: int = Field(default=3, ge=0, le=10)
    gemini_timeout_seconds: float = Field(default=60.0, gt=0.0, le=300.0)

    # Research budget & heuristic coverage targets.
    # Note: coverage_threshold_standard is a heuristic indicator of subquestion
    # coverage, not a measure of scientific confidence or truth.
    max_research_iterations: int = Field(default=3, ge=1, le=10)
    max_sources_per_session: int = Field(default=50, ge=1, le=500)
    research_timeout_seconds: int = Field(default=600, ge=30, le=3600)
    coverage_threshold_standard: float = Field(default=0.70, ge=0.0, le=1.0)

    # Cooperative cancellation polling interval (seconds)
    cancellation_check_interval_seconds: float = Field(default=1.0, gt=0.0)

    # Logging
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    # Optional academic source configuration
    semantic_scholar_api_key: SecretStr = SecretStr("")
    openalex_email: str = ""
    crossref_email: str = ""

    # Provider-specific rate limits, timeouts, retries, and caching
    source_request_timeout_seconds: float = Field(default=15.0, gt=0.0, le=120.0)
    source_max_retries: int = Field(default=3, ge=0, le=10)
    source_cache_ttl_seconds: int = Field(default=3600, ge=0, le=86400)
    openalex_rate_limit_per_sec: float = Field(default=5.0, gt=0.0)
    semantic_scholar_rate_limit_per_sec: float = Field(default=1.0, gt=0.0)
    arxiv_rate_limit_per_sec: float = Field(default=0.5, gt=0.0)
    crossref_rate_limit_per_sec: float = Field(default=5.0, gt=0.0)

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def parse_allowed_origins(cls, value: object) -> list[str]:
        """Support comma-separated string or JSON list for ALLOWED_ORIGINS."""
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(origin).strip() for origin in parsed if str(origin).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        raise ValueError("allowed_origins must be a list or comma-separated string")

    @property
    def is_database_configured(self) -> bool:
        """Return True when a non-empty database URL is configured."""
        return bool(self.database_url.get_secret_value().strip())

    def get_async_database_url(self) -> str:
        """Return the database URL normalized for SQLAlchemy asyncpg.

        Converts postgres:// or postgresql:// to postgresql+asyncpg:// and
        normalizes libpq's sslmode=require to asyncpg's ssl=require.
        """
        raw = self.database_url.get_secret_value().strip()
        if not raw:
            return ""

        if raw.startswith("postgres://"):
            raw = "postgresql+asyncpg://" + raw[len("postgres://") :]
        elif raw.startswith("postgresql://"):
            raw = "postgresql+asyncpg://" + raw[len("postgresql://") :]

        parsed = urlparse(raw)
        if parsed.scheme.startswith("postgresql+asyncpg"):
            query_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
            if "sslmode" in query_params and "ssl" not in query_params:
                query_params["ssl"] = query_params.pop("sslmode")
            raw = urlunparse(parsed._replace(query=urlencode(query_params)))

        return raw


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
