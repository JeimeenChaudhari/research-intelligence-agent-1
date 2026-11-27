"""Workflow runner coordinating LangGraph execution with DB persistence and cancellation."""

import time
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.citations.verifier import CitationVerifier
from app.config import Settings
from app.models.research import AgentExecutionLog
from app.reports.generator import ReportGenerator
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.report_repository import ReportRepository
from app.repositories.research_plan import ResearchPlanRepository
from app.repositories.research_session import ResearchSessionRepository
from app.repositories.source_repository import SourceRepository
from app.repositories.synthesis_repository import SynthesisRepository
from app.research.graph import ResearchGraphDeps, build_research_graph
from app.research.nodes.contradiction_analyzer import ContradictionAnalyzer
from app.research.nodes.evidence_extractor import EvidenceExtractor
from app.research.nodes.evidence_synthesizer import EvidenceSynthesizer
from app.research.nodes.gap_analyzer import GapAnalyzer
from app.research.nodes.planner import ResearchPlanner
from app.research.nodes.query_generator import QueryGenerator
from app.research.nodes.search_executor import SearchExecutor
from app.research.state import ResearchState
from app.services.llm import LLMClient
from app.sources.arxiv import ArxivClient
from app.sources.base import BaseSourceClient
from app.sources.crossref import CrossrefClient
from app.sources.openalex import OpenAlexClient
from app.sources.semantic_scholar import SemanticScholarClient

logger = structlog.get_logger(__name__)


def build_default_graph_deps(settings: Settings) -> ResearchGraphDeps:
    """Construct production ResearchGraphDeps from application Settings."""
    llm = LLMClient(settings)
    openalex = OpenAlexClient(settings)
    s2 = SemanticScholarClient(settings)
    arxiv = ArxivClient(settings)
    crossref = CrossrefClient(settings)

    clients: dict[str, BaseSourceClient] = {
        "openalex": openalex,
        "semantic_scholar": s2,
        "arxiv": arxiv,
        "crossref": crossref,
    }
    return ResearchGraphDeps(
        planner=ResearchPlanner(llm),
        query_generator=QueryGenerator(llm),
        search_executor=SearchExecutor(clients),
        evidence_extractor=EvidenceExtractor(llm),
        gap_analyzer=GapAnalyzer(llm),
        source_clients=clients,
        evidence_synthesizer=EvidenceSynthesizer(llm),
        contradiction_analyzer=ContradictionAnalyzer(llm),
        citation_verifier=CitationVerifier(crossref_client=crossref),
        report_generator=ReportGenerator(llm),
    )


async def _persist_completed_artifacts(
    *,
    session_id: UUID,
    final_state: ResearchState,
    session_factory: async_sessionmaker[AsyncSession],
    model_used: str,
) -> None:
    """Persist plan, sources, evidence, claims, contradictions, citations, and report."""
    async with session_factory() as db:
        subquestion_id_map: dict[int, UUID] = {}
        plan = final_state.get("research_plan")
        if plan is not None:
            plan_repo = ResearchPlanRepository(db)
            saved_plan = await plan_repo.save_plan(session_id, plan)
            loaded_plan = await plan_repo.get_by_session_id(session_id)
            if loaded_plan is not None:
                for sq in loaded_plan.subquestions:
                    subquestion_id_map[sq.order_index] = sq.id
            coverage_eval = final_state.get("coverage_evaluation")
            if coverage_eval is not None and saved_plan is not None:
                await plan_repo.update_subquestion_coverage(session_id, coverage_eval)

        src_repo = SourceRepository(db)
        query_executions = final_state.get("query_executions", [])
        if query_executions:
            await src_repo.save_queries(
                session_id,
                query_executions,
                iteration=max(1, final_state.get("iteration_count", 1)),
                subquestion_ids=subquestion_id_map,
            )

        ranked_sources = final_state.get("ranked_sources", [])
        source_id_map: dict[str, UUID] = {}
        if ranked_sources:
            saved_sources = await src_repo.save_ranked_sources(session_id, ranked_sources)
            for ranked_item, saved_src in zip(ranked_sources, saved_sources, strict=False):
                key = f"{ranked_item.source.provider}:{ranked_item.source.provider_id}"
                source_id_map[key] = saved_src.id

        evidence_items = final_state.get("evidence_items", [])
        evidence_id_map: dict[str, UUID] = {}
        if evidence_items and source_id_map:
            ev_repo = EvidenceRepository(db)
            saved_ev = await ev_repo.save_evidence_items(
                session_id=session_id,
                items=evidence_items,
                source_id_map=source_id_map,
                subquestion_id_map=subquestion_id_map,
            )
            for ev_item, saved_row in zip(evidence_items, saved_ev, strict=False):
                evidence_id_map[ev_item.source_key] = saved_row.id

        claims = final_state.get("claims", [])
        contradictions = final_state.get("contradictions", [])
        syn_repo = SynthesisRepository(db)
        if claims and evidence_id_map:
            await syn_repo.save_claims(
                session_id=session_id,
                claims=claims,
                evidence_id_map=evidence_id_map,
                subquestion_id_map=subquestion_id_map,
                model_used=model_used,
            )
        if contradictions and evidence_id_map and source_id_map:
            await syn_repo.save_contradictions(
                session_id=session_id,
                contradictions=contradictions,
                evidence_id_map=evidence_id_map,
                source_id_map=source_id_map,
            )

        rep_repo = ReportRepository(db)
        citation_checks = final_state.get("citation_checks", [])
        if citation_checks:
            await rep_repo.save_citation_checks(
                session_id=session_id,
                checks=citation_checks,
                source_id_map=source_id_map,
            )
        report = final_state.get("report")
        if report is not None:
            await rep_repo.save_report(session_id=session_id, report=report)


async def run_research_workflow(
    *,
    session_id: UUID,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    deps: ResearchGraphDeps,
) -> ResearchState:
    """Execute the LangGraph research workflow for a persisted session.

    Updates session progress in PostgreSQL after each node completes,
    honors cooperative cancellation flags between nodes, and persists all
    research artifacts upon completion.
    """
    async with session_factory() as db:
        repo = ResearchSessionRepository(db)
        session = await repo.get_by_id(session_id)
        if session is None:
            raise ValueError(f"Research session {session_id} not found.")

        await repo.update_status(session_id, "running", current_node="research_planner")
        initial_state: ResearchState = {
            "session_id": str(session_id),
            "question": session.question,
            "depth": session.depth,
            "date_from": session.date_from.isoformat() if session.date_from else None,
            "date_to": session.date_to.isoformat() if session.date_to else None,
            "research_plan": None,
            "subquestions": [],
            "pending_queries": [],
            "executed_queries": set(),
            "query_executions": [],
            "raw_sources": [],
            "deduplicated_sources": [],
            "ranked_sources": [],
            "evidence_items": [],
            "extracted_source_keys": set(),
            "coverage_evaluation": None,
            "coverage_score": 0.0,
            "identified_gaps": [],
            "claims": [],
            "consensus_findings": [],
            "contradictions": [],
            "citation_checks": [],
            "citation_summary": None,
            "report": None,
            "synthesis_completed": False,
            "report_data": None,
            "iteration_count": 0,
            "max_iterations": settings.max_research_iterations,
            "max_sources": settings.max_sources_per_session,
            "coverage_threshold": settings.coverage_threshold_standard,
            "consecutive_empty_iterations": 0,
            "started_at_monotonic": time.monotonic(),
            "timeout_seconds": settings.research_timeout_seconds,
            "is_cancelled": session.cancellation_requested,
            "stop_reason": None,
            "current_node": "research_planner",
            "nodes_completed": [],
            "total_tokens": 0,
            "errors": [],
        }

    compiled = build_research_graph(deps, checkpointer=MemorySaver())
    config: dict[str, Any] = {"configurable": {"thread_id": str(session_id)}}
    final_state: ResearchState = dict(initial_state)  # type: ignore[assignment]

    try:
        async for event in compiled.astream(initial_state, config=config):
            for node_name, update in event.items():
                if isinstance(update, dict):
                    final_state.update(update)  # type: ignore[typeddict-item]

                async with session_factory() as db:
                    repo = ResearchSessionRepository(db)
                    db_session = await repo.get_by_id(session_id)
                    if db_session is not None and db_session.cancellation_requested:
                        final_state["is_cancelled"] = True
                        await compiled.aupdate_state(config, {"is_cancelled": True})

                    cov = final_state.get("coverage_score", 0.0)
                    await repo.update_status(
                        session_id,
                        "running",
                        current_node=node_name,
                        iteration_count=final_state.get("iteration_count", 0),
                        total_sources=len(final_state.get("deduplicated_sources", [])),
                        coverage_score=Decimal(str(round(cov, 4))),
                    )
                    db.add(
                        AgentExecutionLog(
                            session_id=session_id,
                            node_name=node_name,
                            iteration=max(1, final_state.get("iteration_count", 0)),
                            status="completed",
                            output_summary=(
                                f"sources={len(final_state.get('deduplicated_sources', []))}, "
                                f"coverage={cov:.2f}"
                            ),
                        )
                    )
                    await db.commit()

        if (
            not final_state.get("is_cancelled", False)
            and final_state.get("stop_reason") != "planner_failed"
        ):
            await _persist_completed_artifacts(
                session_id=session_id,
                final_state=final_state,
                session_factory=session_factory,
                model_used=settings.gemini_model,
            )

        async with session_factory() as db:
            repo = ResearchSessionRepository(db)
            if final_state.get("is_cancelled", False):
                await repo.update_status(session_id, "cancelled", current_node="completion_handler")
            elif final_state.get("stop_reason") == "planner_failed":
                await repo.update_status(
                    session_id,
                    "failed",
                    current_node="completion_handler",
                    error_message="Research planner failed to generate a valid plan.",
                    error_node="research_planner",
                )
            else:
                await repo.update_status(session_id, "completed", current_node="completion_handler")
    except Exception as exc:
        logger.error("Workflow execution failed", session_id=str(session_id), error=str(exc))
        async with session_factory() as db:
            repo = ResearchSessionRepository(db)
            await repo.update_status(
                session_id,
                "failed",
                error_message=str(exc),
                error_node=final_state.get("current_node"),
            )
        raise

    return final_state
