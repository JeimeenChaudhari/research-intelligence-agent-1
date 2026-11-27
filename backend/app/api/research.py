"""Research session REST endpoints (Phase 2 persistence stubs)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database.session import get_db
from app.exceptions import ConflictError, NotFoundError
from app.models.research import AgentExecutionLog, ResearchSession
from app.repositories.research_session import ResearchSessionRepository
from app.schemas.research import (
    ResearchCancelResponse,
    ResearchCreateRequest,
    ResearchCreateResponse,
    ResearchDetailResponse,
    ResearchListResponse,
    ResearchProgressResponse,
    ResearchSummaryItem,
)

router = APIRouter(prefix="/api/v1/research", tags=["Research"])


def _to_create_response(session: ResearchSession) -> ResearchCreateResponse:
    return ResearchCreateResponse(
        session_id=session.id,
        status=session.status,
        created_at=session.created_at,
        question=session.question,
        depth=session.depth,
    )


def _to_summary_item(session: ResearchSession) -> ResearchSummaryItem:
    return ResearchSummaryItem(
        session_id=session.id,
        question=session.question,
        depth=session.depth,
        status=session.status,
        created_at=session.created_at,
        completed_at=session.completed_at,
        total_sources=session.total_sources,
        coverage_score=float(session.coverage_score)
        if session.coverage_score is not None
        else None,
    )


def _to_detail_response(session: ResearchSession) -> ResearchDetailResponse:
    return ResearchDetailResponse(
        session_id=session.id,
        question=session.question,
        depth=session.depth,
        date_from=session.date_from,
        date_to=session.date_to,
        status=session.status,
        cancellation_requested=session.cancellation_requested,
        current_node=session.current_node,
        iteration_count=session.iteration_count,
        total_sources=session.total_sources,
        coverage_score=float(session.coverage_score)
        if session.coverage_score is not None
        else None,
        created_at=session.created_at,
        started_at=session.started_at,
        completed_at=session.completed_at,
        error_message=session.error_message,
        agent_version=session.agent_version,
    )


@router.post(
    "",
    response_model=ResearchCreateResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit a research question",
    description="Creates and persists a new research session in 'pending' status.",
)
async def create_research_session(
    payload: ResearchCreateRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ResearchCreateResponse:
    """Create a persisted research session."""
    repo = ResearchSessionRepository(db)
    session = await repo.create(
        question=payload.question.strip(),
        depth=payload.depth,
        date_from=payload.date_from,
        date_to=payload.date_to,
        agent_version=settings.app_version,
        model_used=settings.gemini_model,
    )
    return _to_create_response(session)


@router.get(
    "",
    response_model=ResearchListResponse,
    summary="List research sessions",
    description="Returns paginated research session history ordered newest first.",
)
async def list_research_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session_status: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
) -> ResearchListResponse:
    """List persisted research sessions."""
    repo = ResearchSessionRepository(db)
    sessions, total = await repo.list_sessions(
        page=page,
        page_size=page_size,
        status=session_status,
    )
    return ResearchListResponse(
        items=[_to_summary_item(item) for item in sessions],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{session_id}",
    response_model=ResearchDetailResponse,
    summary="Get research session details",
    description="Retrieves full status and metadata for a single research session.",
)
async def get_research_session(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ResearchDetailResponse:
    """Retrieve a research session by ID."""
    repo = ResearchSessionRepository(db)
    session = await repo.get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")
    return _to_detail_response(session)


@router.get(
    "/{session_id}/progress",
    response_model=ResearchProgressResponse,
    summary="Get research execution progress",
    description="Polling endpoint returning live node progress and heuristic coverage.",
)
async def get_research_progress(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ResearchProgressResponse:
    """Return current progress for a research session."""
    repo = ResearchSessionRepository(db)
    session = await repo.get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")

    logs_result = await db.execute(
        select(AgentExecutionLog.node_name)
        .where(AgentExecutionLog.session_id == session_id)
        .order_by(AgentExecutionLog.created_at.asc())
    )
    nodes_completed = [row[0] for row in logs_result.all()]

    return ResearchProgressResponse(
        session_id=session.id,
        status=session.status,
        current_node=session.current_node,
        iteration_count=session.iteration_count,
        max_iterations=settings.max_research_iterations,
        total_sources=session.total_sources,
        coverage_score=float(session.coverage_score)
        if session.coverage_score is not None
        else None,
        coverage_threshold=settings.coverage_threshold_standard,
        cancellation_requested=session.cancellation_requested,
        nodes_completed=nodes_completed,
    )


@router.post(
    "/{session_id}/cancel",
    response_model=ResearchCancelResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request cooperative cancellation",
    description="Requests cancellation of a pending or running research session.",
)
async def cancel_research_session(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ResearchCancelResponse:
    """Set cooperative cancellation flag for a pending or running session."""
    repo = ResearchSessionRepository(db)
    session = await repo.get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")

    if session.status not in {"pending", "running"}:
        raise ConflictError(
            f"Research session {session_id} cannot be cancelled in '{session.status}' state."
        )

    await repo.request_cancellation(session_id)
    return ResearchCancelResponse(
        session_id=session.id,
        status="cancellation_requested",
        message="Cancellation requested. The session will stop at the next checkpoint.",
    )
