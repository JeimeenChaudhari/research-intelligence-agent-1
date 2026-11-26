"""Tests for the GET /health endpoint."""

import pytest
from httpx import AsyncClient

from app.config import Settings


async def test_health_returns_200(client: AsyncClient) -> None:
    """GET /health returns HTTP 200 OK."""
    response = await client.get("/health")
    assert response.status_code == 200


async def test_health_response_shape(client: AsyncClient) -> None:
    """GET /health response includes all expected top-level fields."""
    response = await client.get("/health")
    data = response.json()

    assert set(data.keys()) == {"status", "version", "environment", "timestamp", "checks"}
    assert "database" in data["checks"]


async def test_health_status_is_healthy(client: AsyncClient) -> None:
    """GET /health reports status as 'healthy'."""
    response = await client.get("/health")
    assert response.json()["status"] == "healthy"


async def test_health_database_not_configured(client: AsyncClient) -> None:
    """In Phase 1, database check reports 'not_configured'."""
    response = await client.get("/health")
    assert response.json()["checks"]["database"] == "not_configured"


async def test_health_version_matches_config(client: AsyncClient, test_settings: Settings) -> None:
    """GET /health version and environment match application Settings."""
    response = await client.get("/health")
    data = response.json()
    assert data["version"] == test_settings.app_version
    assert data["environment"] == test_settings.environment


async def test_health_database_connected(db_client: AsyncClient) -> None:
    """GET /health returns 200 and 'connected' when database SELECT 1 succeeds."""
    response = await db_client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["checks"]["database"] == "connected"


async def test_health_database_disconnected_returns_503(
    test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """GET /health returns 503 and 'disconnected' when database check fails."""
    from httpx import ASGITransport

    from app.api import health as health_module
    from app.main import create_app

    app = create_app(settings=test_settings)
    app.state.db_engine = object()

    async def _fail_check(_engine: object) -> bool:
        return False

    monkeypatch.setattr(health_module, "check_db_connection", _fail_check)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as ac:
        response = await ac.get("/health")

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "unhealthy"
    assert data["checks"]["database"] == "disconnected"
