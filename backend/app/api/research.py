"""Research session REST endpoints (Phase 2 persistence stubs)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database.session import get_db
from app.exceptions import ConflictError, NotFoundError
from app.models.research import AgentExecutionLog, Evidence, ResearchSession, Source
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.report_repository import ReportRepository
from app.repositories.research_plan import ResearchPlanRepository
from app.repositories.research_session import ResearchSessionRepository
from app.schemas.report import EvidenceItemResponse, EvidenceListResponse, ReportResponse
from app.schemas.research import (
    ResearchCancelResponse,
    ResearchCreateRequest,
    ResearchCreateResponse,
    ResearchDetailResponse,
    ResearchListResponse,
    ResearchPlanResponse,
    ResearchProgressResponse,
    ResearchSummaryItem,
    SourceDetailResponse,
    SourceListResponse,
    SourceSummaryResponse,
    SubquestionResponse,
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


@router.get(
    "/{session_id}/plan",
    response_model=ResearchPlanResponse,
    summary="Get research plan",
    description="Retrieves the structured research plan and subquestions for a session.",
)
async def get_research_plan(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ResearchPlanResponse:
    """Return the persisted research plan for a session."""
    plan_repo = ResearchPlanRepository(db)
    plan = await plan_repo.get_by_session_id(session_id)
    if plan is None:
        raise NotFoundError(f"Research plan for session {session_id} not found.")

    ordered_subqs = sorted(plan.subquestions, key=lambda s: s.order_index)
    return ResearchPlanResponse(
        plan_id=plan.id,
        session_id=plan.session_id,
        main_question=plan.main_question,
        research_objectives=list(plan.research_objectives),
        scope=plan.scope,
        comparison_dimensions=list(plan.comparison_dimensions or []),
        research_strategy=plan.research_strategy,
        potential_gaps=list(plan.potential_gaps or []),
        subquestions=[
            SubquestionResponse(
                id=sq.id,
                question_text=sq.question_text,
                order_index=sq.order_index,
                is_covered=sq.is_covered,
                evidence_count=sq.evidence_count,
                coverage_notes=sq.coverage_notes,
            )
            for sq in ordered_subqs
        ],
    )


@router.get(
    "/{session_id}/sources",
    response_model=SourceListResponse,
    summary="List discovered sources",
    description="Retrieves paginated sources discovered in a research session.",
)
async def list_session_sources(
    session_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> SourceListResponse:
    """List sources for a session ordered by relevance score."""
    session = await ResearchSessionRepository(db).get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")

    all_rows = (
        (
            await db.execute(
                select(Source)
                .where(Source.session_id == session_id)
                .order_by(Source.relevance_score.desc())
            )
        )
        .scalars()
        .all()
    )
    offset = (page - 1) * page_size
    paged = all_rows[offset : offset + page_size]

    return SourceListResponse(
        items=[_to_source_summary(src) for src in paged],
        total=len(all_rows),
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{session_id}/sources/{source_id}",
    response_model=SourceDetailResponse,
    summary="Get source details",
    description="Retrieves full metadata and abstract for a single source.",
)
async def get_session_source_detail(
    session_id: UUID,
    source_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> SourceDetailResponse:
    """Retrieve a single source within a research session."""
    result = await db.execute(
        select(Source).where(Source.id == source_id, Source.session_id == session_id)
    )
    src = result.scalar_one_or_none()
    if src is None:
        raise NotFoundError(f"Source {source_id} not found in session {session_id}.")

    summary = _to_source_summary(src)
    return SourceDetailResponse(
        **summary.model_dump(),
        session_id=src.session_id,
        abstract=src.abstract,
        relevance_factors=src.relevance_factors,
        metadata_completeness=float(src.metadata_completeness)
        if src.metadata_completeness is not None
        else None,
    )


def _to_source_summary(src: Source) -> SourceSummaryResponse:
    return SourceSummaryResponse(
        source_id=src.id,
        title=src.title,
        authors=list(src.authors or []),
        publication_year=src.publication_year,
        doi=src.doi,
        venue=src.venue,
        url=src.url,
        citation_count=src.citation_count,
        publication_type=src.publication_type,
        relevance_score=float(src.relevance_score) if src.relevance_score is not None else None,
        has_abstract=src.has_abstract,
        primary_provider=src.primary_provider,
        providers=list((src.provider_ids or {}).keys()),
    )


@router.get(
    "/{session_id}/evidence",
    response_model=EvidenceListResponse,
    summary="List extracted evidence",
    description="Retrieves paginated extracted evidence items for a research session.",
)
async def list_session_evidence(
    session_id: UUID,
    subquestion_id: UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> EvidenceListResponse:
    """List extracted evidence items for a session."""
    session = await ResearchSessionRepository(db).get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")

    all_rows: list[Evidence] = await EvidenceRepository(db).list_for_session(
        session_id, subquestion_id=subquestion_id
    )
    offset = (page - 1) * page_size
    paged = all_rows[offset : offset + page_size]

    return EvidenceListResponse(
        items=[
            EvidenceItemResponse(
                evidence_id=ev.id,
                source_id=ev.source_id,
                subquestion_id=ev.subquestion_id,
                research_objective=ev.research_objective,
                methodology=ev.methodology,
                dataset_or_setting=ev.dataset_or_setting,
                key_findings=ev.key_findings,
                limitations=ev.limitations,
                supporting_passage=ev.supporting_passage,
                evidence_type=ev.evidence_type,
                relevance_score=float(ev.relevance_score)
                if ev.relevance_score is not None
                else None,
                extraction_confidence=ev.extraction_confidence,
                has_missing_fields=ev.has_missing_fields,
            )
            for ev in paged
        ],
        total=len(all_rows),
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{session_id}/report",
    response_model=ReportResponse,
    summary="Get final research report",
    description="Retrieves the generated, citation-verified research report for a session.",
)
async def get_session_report(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    """Retrieve the final research report for a session."""
    session = await ResearchSessionRepository(db).get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")
    if session.status == "failed":
        raise ConflictError(f"Research session {session_id} failed before report generation.")

    report = await ReportRepository(db).get_by_session_id(session_id)
    if report is None:
        raise NotFoundError(f"Report for session {session_id} has not been generated yet.")

    return ReportResponse(
        report_id=report.id,
        session_id=report.session_id,
        title=report.title,
        executive_summary=report.executive_summary,
        research_question=report.research_question,
        scope=report.scope,
        methodology_summary=report.methodology_summary,
        process_summary=report.process_summary,
        key_findings=list(report.key_findings),
        consensus_findings=list(report.consensus_findings or []),
        contradictory_findings=list(report.contradictory_findings or []),
        research_gaps=list(report.research_gaps or []),
        limitations=report.limitations,
        conclusion=report.conclusion,
        recommendations=list(report.recommendations or []),
        references=list(report.references),
        citation_summary=dict(report.citation_summary or {}),
        coverage_summary=dict(report.coverage_summary or {}),
        total_sources_found=report.total_sources_found,
        total_sources_used=report.total_sources_used,
        iterations_completed=report.iterations_completed,
        research_stopped_reason=report.research_stopped_reason,
        generated_at=report.created_at,
    )


@router.get(
    "/{session_id}/evidence",
    response_model=EvidenceListResponse,
    summary="List extracted evidence",
    description="Retrieves paginated extracted evidence items for a research session.",
)
async def list_session_evidence(
    session_id: UUID,
    subquestion_id: UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> EvidenceListResponse:
    """List extracted evidence items for a session."""
    session = await ResearchSessionRepository(db).get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")

    all_rows: list[Evidence] = await EvidenceRepository(db).list_for_session(
        session_id, subquestion_id=subquestion_id
    )
    offset = (page - 1) * page_size
    paged = all_rows[offset : offset + page_size]

    return EvidenceListResponse(
        items=[
            EvidenceItemResponse(
                evidence_id=ev.id,
                source_id=ev.source_id,
                subquestion_id=ev.subquestion_id,
                research_objective=ev.research_objective,
                methodology=ev.methodology,
                dataset_or_setting=ev.dataset_or_setting,
                key_findings=ev.key_findings,
                limitations=ev.limitations,
                supporting_passage=ev.supporting_passage,
                evidence_type=ev.evidence_type,
                relevance_score=float(ev.relevance_score)
                if ev.relevance_score is not None
                else None,
                extraction_confidence=ev.extraction_confidence,
                has_missing_fields=ev.has_missing_fields,
            )
            for ev in paged
        ],
        total=len(all_rows),
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{session_id}/report",
    response_model=ReportResponse,
    summary="Get final research report",
    description="Retrieves the generated, citation-verified research report for a session.",
)
async def get_session_report(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    """Retrieve the final research report for a session."""
    session = await ResearchSessionRepository(db).get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")
    if session.status == "failed":
        raise ConflictError(f"Research session {session_id} failed before report generation.")

    report = await ReportRepository(db).get_by_session_id(session_id)
    if report is None:
        raise NotFoundError(f"Report for session {session_id} has not been generated yet.")

    return ReportResponse(
        report_id=report.id,
        session_id=report.session_id,
        title=report.title,
        executive_summary=report.executive_summary,
        research_question=report.research_question,
        scope=report.scope,
        methodology_summary=report.methodology_summary,
        process_summary=report.process_summary,
        key_findings=list(report.key_findings),
        consensus_findings=list(report.consensus_findings or []),
        contradictory_findings=list(report.contradictory_findings or []),
        research_gaps=list(report.research_gaps or []),
        limitations=report.limitations,
        conclusion=report.conclusion,
        recommendations=list(report.recommendations or []),
        references=list(report.references),
        citation_summary=dict(report.citation_summary or {}),
        coverage_summary=dict(report.coverage_summary or {}),
        total_sources_found=report.total_sources_found,
        total_sources_used=report.total_sources_used,
        iterations_completed=report.iterations_completed,
        research_stopped_reason=report.research_stopped_reason,
        generated_at=report.created_at,
    )


@router.get(
    "/{session_id}/evidence",
    response_model=EvidenceListResponse,
    summary="List extracted evidence",
    description="Retrieves paginated extracted evidence items for a research session.",
)
async def list_session_evidence(
    session_id: UUID,
    subquestion_id: UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> EvidenceListResponse:
    """List extracted evidence items for a session."""
    session = await ResearchSessionRepository(db).get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")

    all_rows: list[Evidence] = await EvidenceRepository(db).list_for_session(
        session_id, subquestion_id=subquestion_id
    )
    offset = (page - 1) * page_size
    paged = all_rows[offset : offset + page_size]

    return EvidenceListResponse(
        items=[
            EvidenceItemResponse(
                evidence_id=ev.id,
                source_id=ev.source_id,
                subquestion_id=ev.subquestion_id,
                research_objective=ev.research_objective,
                methodology=ev.methodology,
                dataset_or_setting=ev.dataset_or_setting,
                key_findings=ev.key_findings,
                limitations=ev.limitations,
                supporting_passage=ev.supporting_passage,
                evidence_type=ev.evidence_type,
                relevance_score=float(ev.relevance_score)
                if ev.relevance_score is not None
                else None,
                extraction_confidence=ev.extraction_confidence,
                has_missing_fields=ev.has_missing_fields,
            )
            for ev in paged
        ],
        total=len(all_rows),
        page=page,
        page_size=page_size,
    )


@router.get(
    "/{session_id}/report",
    response_model=ReportResponse,
    summary="Get final research report",
    description="Retrieves the generated, citation-verified research report for a session.",
)
async def get_session_report(
    session_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    """Retrieve the final research report for a session."""
    session = await ResearchSessionRepository(db).get_by_id(session_id)
    if session is None:
        raise NotFoundError(f"Research session {session_id} does not exist.")
    if session.status == "failed":
        raise ConflictError(f"Research session {session_id} failed before report generation.")

    report = await ReportRepository(db).get_by_session_id(session_id)
    if report is None:
        raise NotFoundError(f"Report for session {session_id} has not been generated yet.")

    return ReportResponse(
        report_id=report.id,
        session_id=report.session_id,
        title=report.title,
        executive_summary=report.executive_summary,
        research_question=report.research_question,
        scope=report.scope,
        methodology_summary=report.methodology_summary,
        process_summary=report.process_summary,
        key_findings=list(report.key_findings),
        consensus_findings=list(report.consensus_findings or []),
        contradictory_findings=list(report.contradictory_findings or []),
        research_gaps=list(report.research_gaps or []),
        limitations=report.limitations,
        conclusion=report.conclusion,
        recommendations=list(report.recommendations or []),
        references=list(report.references),
        citation_summary=dict(report.citation_summary or {}),
        coverage_summary=dict(report.coverage_summary or {}),
        total_sources_found=report.total_sources_found,
        total_sources_used=report.total_sources_used,
        iterations_completed=report.iterations_completed,
        research_stopped_reason=report.research_stopped_reason,
        generated_at=report.created_at,
    )
