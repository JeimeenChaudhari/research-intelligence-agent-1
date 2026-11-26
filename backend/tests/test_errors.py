"""Tests for RFC 7807 error handling."""

from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from app.config import Settings
from app.exceptions import ConfigurationError, ConflictError, NotFoundError
from app.main import create_app


async def test_404_returns_rfc7807(client: AsyncClient) -> None:
    """Unknown routes return an RFC 7807 Problem Details JSON response."""
    response = await client.get("/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")

    data = response.json()
    assert data["status"] == 404
    assert data["title"] == "Not Found"
    assert data["instance"] == "/does-not-exist"
    assert "detail" in data


async def test_method_not_allowed_returns_405(client: AsyncClient) -> None:
    """Disallowed HTTP method returns 405 in RFC 7807 format."""
    response = await client.post("/health")
    assert response.status_code == 405
    assert response.headers["content-type"].startswith("application/problem+json")

    data = response.json()
    assert data["status"] == 405
    assert data["title"] == "Method Not Allowed"
    assert data["instance"] == "/health"


async def test_app_error_returns_rfc7807() -> None:
    """Custom AppError subclasses map to their configured status and title."""
    app = create_app(Settings(environment="test", log_level="WARNING"))

    @app.get("/test-not-found")
    async def raise_not_found() -> None:
        raise NotFoundError("Session xyz not found.")

    @app.get("/test-conflict")
    async def raise_conflict() -> None:
        raise ConflictError("Session already completed.")

    @app.get("/test-config-error")
    async def raise_config_error() -> None:
        raise ConfigurationError("Missing API key.")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r1 = await ac.get("/test-not-found")
        assert r1.status_code == 404
        assert r1.json()["title"] == "Not Found"
        assert r1.json()["detail"] == "Session xyz not found."

        r2 = await ac.get("/test-conflict")
        assert r2.status_code == 409
        assert r2.json()["title"] == "Conflict"

        r3 = await ac.get("/test-config-error")
        assert r3.status_code == 500
        assert r3.json()["title"] == "Configuration Error"


async def test_validation_error_returns_422_rfc7807() -> None:
    """RequestValidationError returns 422 in RFC 7807 format."""
    app = create_app(Settings(environment="test", log_level="WARNING"))

    class Item(BaseModel):
        count: int

    @app.post("/test-validate")
    async def validate_item(item: Item) -> dict[str, int]:
        return {"count": item.count}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post("/test-validate", json={"count": "not-an-int"})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    data = response.json()
    assert data["status"] == 422
    assert data["title"] == "Validation Error"
    assert "count" in data["detail"]


async def test_unhandled_exception_hides_traceback_in_production() -> None:
    """Unhandled exceptions in production do not expose internal tracebacks."""
    app = create_app(Settings(environment="production", log_level="WARNING"))

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("sensitive internal detail")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/boom")

    assert response.status_code == 500
    data = response.json()
    assert data["title"] == "Internal Server Error"
    assert data["detail"] == "An unexpected error occurred."
    assert "traceback" not in data
    assert "sensitive internal detail" not in str(data)


async def test_unhandled_exception_includes_traceback_in_development() -> None:
    """Unhandled exceptions in development include detail and traceback."""
    app = create_app(Settings(environment="development", log_level="WARNING"))

    @app.get("/boom-dev")
    async def boom_dev() -> None:
        raise RuntimeError("dev failure")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        response = await ac.get("/boom-dev")

    assert response.status_code == 500
    data = response.json()
    assert data["detail"] == "dev failure"
    assert "traceback" in data
