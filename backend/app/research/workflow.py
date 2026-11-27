"""Workflow runner coordinating LangGraph execution with DB persistence and cancellation."""

import time
from decimal import Decimal
from typing import Any
from uuid import UUID

import structlog
from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.models.research import AgentExecutionLog
from app.repositories.research_session import ResearchSessionRepository
from app.research.graph import ResearchGraphDeps, build_research_graph
from app.research.state import ResearchState

logger = structlog.get_logger(__name__)


async def run_research_workflow(
    *,
    session_id: UUID,
    settings: Settings,
    session_factory: async_sessionmaker[AsyncSession],
    deps: ResearchGraphDeps,
) -> ResearchState:
    """Execute the LangGraph research workflow for a persisted session.

    Updates session progress in PostgreSQL after each node completes and
    honors cooperative cancellation flags between nodes.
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
