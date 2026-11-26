"""Async SQLAlchemy engine, session factory, and health check helpers."""

import ssl
from collections.abc import AsyncIterator

import structlog
from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import Settings
from app.exceptions import ConfigurationError

logger = structlog.get_logger(__name__)


def create_engine_from_settings(settings: Settings) -> AsyncEngine | None:
    """Create an async SQLAlchemy engine if DATABASE_URL is configured."""
    db_url = settings.get_async_database_url()
    if not db_url:
        return None

    connect_args: dict[str, object] = {}
    if db_url.startswith("postgresql+asyncpg") and "ssl=require" in db_url:
        ssl_ctx = ssl.create_default_context()
        connect_args["ssl"] = ssl_ctx
        # Remove ssl=require from query string if passing ssl context object,
        # or let asyncpg handle ssl=require cleanly; asyncpg accepts ssl="require"
        # directly in URL, so we only pass connect_args if needed.
        connect_args.clear()

    return create_async_engine(
        db_url,
        echo=False,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args=connect_args,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create an async session factory bound to the given engine."""
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def check_db_connection(engine: AsyncEngine) -> bool:
    """Verify database connectivity with a lightweight SELECT 1 query."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning("Database health check failed", exc_type=type(exc).__name__)
        return False


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async database session."""
    session_factory: async_sessionmaker[AsyncSession] | None = getattr(
        request.app.state, "db_session_factory", None
    )
    if session_factory is None:
        raise ConfigurationError("Database is not configured.")

    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
