"""Health check endpoint."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.database.session import check_db_connection

router = APIRouter(tags=["Health"])


class HealthChecks(BaseModel):
    """Dependency health check statuses."""

    database: str


class HealthResponse(BaseModel):
    """Response model for GET /health."""

    status: str
    version: str
    environment: str
    timestamp: datetime
    checks: HealthChecks


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Application health check",
    description="Returns service health, version, environment, and dependency check status.",
)
async def health_check(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    """Return current application health status and verify DB connectivity."""
    db_engine = getattr(request.app.state, "db_engine", None)
    if db_engine is None:
        db_status = "not_configured"
        overall_status = "healthy"
    else:
        is_connected = await check_db_connection(db_engine)
        if is_connected:
            db_status = "connected"
            overall_status = "healthy"
        else:
            db_status = "disconnected"
            overall_status = "unhealthy"
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status=overall_status,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
        checks=HealthChecks(database=db_status),
    )
