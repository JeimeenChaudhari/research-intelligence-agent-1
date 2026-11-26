"""Repository for ResearchSession persistence and lifecycle operations."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.research import ResearchSession


class ResearchSessionRepository:
    """Data access methods for ResearchSession."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def create(
        self,
        *,
        question: str,
        depth: str = "standard",
        date_from: date | None = None,
        date_to: date | None = None,
        agent_version: str | None = None,
        model_used: str | None = None,
    ) -> ResearchSession:
        """Create and persist a new research session in 'pending' status."""
        session = ResearchSession(
            question=question,
            depth=depth,
            date_from=date_from,
            date_to=date_to,
            status="pending",
            agent_version=agent_version,
            model_used=model_used,
        )
        self._db.add(session)
        await self._db.commit()
        await self._db.refresh(session)
        return session

    async def get_by_id(self, session_id: UUID) -> ResearchSession | None:
        """Fetch a single research session by UUID, or None if not found."""
        result = await self._db.execute(
            select(ResearchSession).where(ResearchSession.id == session_id)
        )
        return result.scalar_one_or_none()

    async def list_sessions(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        status: str | None = None,
    ) -> tuple[list[ResearchSession], int]:
        """Return a paginated list of sessions ordered newest-first plus total count."""
        filters = []
        if status is not None:
            filters.append(ResearchSession.status == status)

        count_stmt = select(func.count(ResearchSession.id)).where(*filters)
        total_result = await self._db.execute(count_stmt)
        total = int(total_result.scalar_one())

        offset = (page - 1) * page_size
        items_stmt = (
            select(ResearchSession)
            .where(*filters)
            .order_by(ResearchSession.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        items_result = await self._db.execute(items_stmt)
        return list(items_result.scalars().all()), total

    async def update_status(
        self,
        session_id: UUID,
        status: str,
        *,
        current_node: str | None = None,
        iteration_count: int | None = None,
        total_sources: int | None = None,
        coverage_score: Decimal | None = None,
        error_message: str | None = None,
        error_node: str | None = None,
    ) -> ResearchSession | None:
        """Update session execution status and optional progress/error metadata."""
        session = await self.get_by_id(session_id)
        if session is None:
            return None

        session.status = status
        now = datetime.now(UTC)
        if status == "running" and session.started_at is None:
            session.started_at = now
        if status in {"completed", "failed", "cancelled", "interrupted"}:
            session.completed_at = now

        if current_node is not None:
            session.current_node = current_node
        if iteration_count is not None:
            session.iteration_count = iteration_count
        if total_sources is not None:
            session.total_sources = total_sources
        if coverage_score is not None:
            session.coverage_score = coverage_score
        if error_message is not None:
            session.error_message = error_message
        if error_node is not None:
            session.error_node = error_node

        await self._db.commit()
        await self._db.refresh(session)
        return session

    async def request_cancellation(self, session_id: UUID) -> ResearchSession | None:
        """Set cooperative cancellation flag for a pending or running session."""
        session = await self.get_by_id(session_id)
        if session is None:
            return None

        session.cancellation_requested = True
        await self._db.commit()
        await self._db.refresh(session)
        return session

    async def mark_interrupted_sessions(self) -> int:
        """Mark any stale 'running' sessions as 'interrupted' on application startup.

        Returns the number of sessions transitioned.
        """
        now = datetime.now(UTC)
        stmt = (
            update(ResearchSession)
            .where(ResearchSession.status == "running")
            .values(
                status="interrupted",
                completed_at=now,
                error_message="Process restarted while research session was running.",
            )
        )
        result = await self._db.execute(stmt)
        await self._db.commit()
        return int(result.rowcount or 0)
