"""Tests for Pydantic Settings configuration and secret masking."""

import pytest

from app.config import Settings


def test_default_settings_load(monkeypatch: pytest.MonkeyPatch) -> None:
    """Settings loads cleanly with defaults when no .env file is used."""
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("MAX_RESEARCH_ITERATIONS", raising=False)
    settings = Settings(_env_file=None)

    assert settings.app_name == "Research Intelligence Agent"
    assert settings.app_version == "0.1.0"


def test_environment_defaults_to_development(monkeypatch: pytest.MonkeyPatch) -> None:
    """Environment defaults to 'development'."""
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    settings = Settings(_env_file=None)
    assert settings.environment == "development"


def test_max_iterations_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Standard MVP max research iterations defaults to 3."""
    monkeypatch.delenv("MAX_RESEARCH_ITERATIONS", raising=False)
    settings = Settings(_env_file=None)
    assert settings.max_research_iterations == 3


def test_coverage_threshold_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Standard MVP heuristic coverage threshold defaults to 0.70."""
    monkeypatch.delenv("COVERAGE_THRESHOLD_STANDARD", raising=False)
    settings = Settings(_env_file=None)
    assert settings.coverage_threshold_standard == 0.70


def test_allowed_origins_parses_comma_separated_string() -> None:
    """ALLOWED_ORIGINS accepts a comma-separated string."""
    settings = Settings(
        _env_file=None,
        allowed_origins="http://localhost:3000, https://example.vercel.app",
    )
    assert settings.allowed_origins == [
        "http://localhost:3000",
        "https://example.vercel.app",
    ]


def test_secret_str_not_logged() -> None:
    """SecretStr fields mask their underlying value in str() and repr()."""
    secret_value = "super-secret-gemini-key-12345"
    settings = Settings(_env_file=None, gemini_api_key=secret_value)

    assert secret_value not in str(settings.gemini_api_key)
    assert secret_value not in repr(settings.gemini_api_key)
    assert secret_value not in repr(settings)
    assert settings.gemini_api_key.get_secret_value() == secret_value


def test_allowed_origins_invalid_type_raises() -> None:
    """Invalid type for allowed_origins raises a validation error."""
    with pytest.raises(ValueError, match="allowed_origins"):
        Settings(_env_file=None, allowed_origins=123)


def test_setup_logging_dev_and_prod() -> None:
    """setup_logging configures structlog without errors in dev and prod modes."""
    from app.logging_config import setup_logging

    setup_logging(Settings(_env_file=None, environment="development", log_level="DEBUG"))
    setup_logging(Settings(_env_file=None, environment="production", log_level="WARNING"))
