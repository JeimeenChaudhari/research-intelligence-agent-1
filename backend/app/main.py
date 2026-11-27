"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.research import router as research_router
from app.config import Settings, get_settings
from app.database.session import create_engine_from_settings, create_session_factory
from app.logging_config import setup_logging
from app.middleware import register_exception_handlers
from app.repositories.research_session import ResearchSessionRepository

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown lifecycle.

    On startup, marks any stale 'running' research sessions as 'interrupted'
    if a database is configured. On shutdown, disposes the database engine.
    """
    settings: Settings = app.state.settings
    setup_logging(settings)

    session_factory = getattr(app.state, "db_session_factory", None)
    if session_factory is not None:
        try:
            async with session_factory() as db:
                repo = ResearchSessionRepository(db)
                interrupted_count = await repo.mark_interrupted_sessions()
                if interrupted_count > 0:
                    logger.warning(
                        "Marked stale running sessions as interrupted",
                        count=interrupted_count,
                    )
        except Exception as exc:
            logger.error(
                "Startup interruption check failed",
                exc_type=type(exc).__name__,
            )

    logger.info(
        "Application started",
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        database_configured=settings.is_database_configured,
    )
    yield

    db_engine = getattr(app.state, "db_engine", None)
    if db_engine is not None:
        await db_engine.dispose()

    logger.info("Application shutting down", app_name=settings.app_name)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    is_prod = resolved_settings.environment == "production"

    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description="Autonomous evidence-based academic research assistant.",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    db_engine = create_engine_from_settings(resolved_settings)
    app.state.db_engine = db_engine
    app.state.db_session_factory = (
        create_session_factory(db_engine) if db_engine is not None else None
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Accept"],
    )

    register_exception_handlers(app, resolved_settings)
    app.include_router(health_router)
    app.include_router(research_router)

    return app


app = create_app()
