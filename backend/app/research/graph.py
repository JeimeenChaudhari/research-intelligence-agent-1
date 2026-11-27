"""LangGraph StateGraph wiring the autonomous research workflow."""

from dataclasses import dataclass
from datetime import date
from typing import Any

import structlog
from langgraph.graph import END, START, StateGraph

from app.citations.verifier import CitationVerifier
from app.evaluation.coverage import evaluate_coverage
from app.reports.generator import ReportGenerator
from app.research.nodes.contradiction_analyzer import ContradictionAnalyzer
from app.research.nodes.evidence_extractor import EvidenceExtractor
from app.research.nodes.evidence_synthesizer import EvidenceSynthesizer
from app.research.nodes.gap_analyzer import GapAnalyzer
from app.research.nodes.planner import ResearchPlanner
from app.research.nodes.query_generator import QueryGenerator
from app.research.nodes.search_executor import SearchExecutor
from app.research.routing import (
    evaluate_stop_reason,
    route_after_planner,
    route_research_decision,
)
from app.research.state import ResearchState
from app.retrieval.deduplicator import deduplicate_sources
from app.retrieval.ranker import rank_sources
from app.schemas.planner import ResearchPlanOutput
from app.sources.base import BaseSourceClient, SearchFilters

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class ResearchGraphDeps:
    """Injected dependencies for the LangGraph research nodes."""

    planner: ResearchPlanner
    query_generator: QueryGenerator
    search_executor: SearchExecutor
    evidence_extractor: EvidenceExtractor
    gap_analyzer: GapAnalyzer
    source_clients: dict[str, BaseSourceClient]
    evidence_synthesizer: EvidenceSynthesizer | None = None
    contradiction_analyzer: ContradictionAnalyzer | None = None
    citation_verifier: CitationVerifier | None = None
    report_generator: ReportGenerator | None = None


def _parse_iso_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def build_research_graph(
    deps: ResearchGraphDeps,
    *,
    checkpointer: Any | None = None,
) -> Any:
    """Build and compile the single LangGraph StateGraph for research execution."""

    async def research_planner_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        errors = list(state.get("errors", []))
        try:
            plan, usage = await deps.planner.plan(
                question=state["question"],
                depth=state.get("depth", "standard"),
                date_from=_parse_iso_date(state.get("date_from")),
                date_to=_parse_iso_date(state.get("date_to")),
            )
            completed.append("research_planner")
            return {
                "research_plan": plan,
                "subquestions": [sq.question_text for sq in plan.subquestions],
                "current_node": "research_planner",
                "nodes_completed": completed,
                "total_tokens": state.get("total_tokens", 0) + usage.total_tokens,
            }
        except Exception as exc:
            logger.error("Planner node failed", error=str(exc))
            errors.append(f"research_planner: {exc}")
            completed.append("research_planner")
            return {
                "research_plan": None,
                "stop_reason": "planner_failed",
                "current_node": "research_planner",
                "nodes_completed": completed,
                "errors": errors,
            }

    async def query_generator_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        plan: ResearchPlanOutput | None = state.get("research_plan")
        executed = set(state.get("executed_queries", set()))
        gaps = state.get("identified_gaps", [])
        tokens = state.get("total_tokens", 0)

        if gaps and plan is not None:
            providers = list(plan.suggested_sources) or ["openalex", "semantic_scholar", "arxiv"]
            pending = []
            for gap in gaps:
                gap_queries, usage = await deps.query_generator.generate_gap_queries(
                    main_question=plan.main_question,
                    gap_descriptions=[gap.gap_description, *gap.suggested_query_directions],
                    providers=providers,
                    executed_queries=executed,
                    subquestion_index=gap.subquestion_index,
                )
                for q in gap_queries:
                    executed.add((q.query_text.lower(), q.provider))
                pending.extend(gap_queries)
                if usage is not None:
                    tokens += usage.total_tokens
        elif plan is not None:
            pending = deps.query_generator.generate_initial_queries(
                plan,
                executed_queries=executed,
            )
        else:
            pending = []

        completed.append("query_generator")
        return {
            "pending_queries": pending,
            "current_node": "query_generator",
            "nodes_completed": completed,
            "total_tokens": tokens,
        }

    async def search_executor_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        pending = state.get("pending_queries", [])
        executed = set(state.get("executed_queries", set()))
        filters = SearchFilters(
            limit=10,
            date_from=_parse_iso_date(state.get("date_from")),
            date_to=_parse_iso_date(state.get("date_to")),
        )

        new_sources, telemetry = await deps.search_executor.execute(pending, filters=filters)
        for q in pending:
            executed.add((q.query_text.lower(), q.provider))

        all_raw = list(state.get("raw_sources", [])) + new_sources
        all_telemetry = list(state.get("query_executions", [])) + telemetry
        completed.append("search_executor")
        return {
            "raw_sources": all_raw,
            "executed_queries": executed,
            "query_executions": all_telemetry,
            "pending_queries": [],
            "iteration_count": state.get("iteration_count", 0) + 1,
            "current_node": "search_executor",
            "nodes_completed": completed,
        }

    async def deduplicate_and_rank_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        prev_dedup_count = len(state.get("deduplicated_sources", []))
        deduped = deduplicate_sources(state.get("raw_sources", []))

        new_unique_count = len(deduped) - prev_dedup_count
        consecutive_empty = (
            state.get("consecutive_empty_iterations", 0) + 1 if new_unique_count <= 0 else 0
        )

        ranked = rank_sources(
            deduped,
            main_question=state["question"],
            subquestions=state.get("subquestions", []),
        )
        completed.append("deduplicate_and_rank")
        return {
            "deduplicated_sources": deduped,
            "ranked_sources": ranked,
            "consecutive_empty_iterations": consecutive_empty,
            "current_node": "deduplicate_and_rank",
            "nodes_completed": completed,
        }

    async def evidence_extractor_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        errors = list(state.get("errors", []))
        extracted_keys = set(state.get("extracted_source_keys", set()))

        batch = await deps.evidence_extractor.extract_batch(
            state.get("ranked_sources", []),
            main_question=state["question"],
            subquestions=state.get("subquestions", []),
            already_extracted_keys=extracted_keys,
        )
        for item in batch.evidence_items:
            extracted_keys.add(item.source_key)
        for failed_key in batch.failed_source_keys:
            errors.append(f"evidence_extractor:{failed_key}")

        all_evidence = list(state.get("evidence_items", [])) + batch.evidence_items
        completed.append("evidence_extractor")
        return {
            "evidence_items": all_evidence,
            "extracted_source_keys": extracted_keys,
            "current_node": "evidence_extractor",
            "nodes_completed": completed,
            "total_tokens": state.get("total_tokens", 0) + batch.total_tokens,
            "errors": errors,
        }

    async def coverage_evaluator_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        threshold = state.get("coverage_threshold", 0.70)
        evaluation = evaluate_coverage(
            subquestions=state.get("subquestions", []),
            evidence_items=state.get("evidence_items", []),
            coverage_threshold=threshold,
        )
        stop_reason = evaluate_stop_reason(state)
        completed.append("coverage_evaluator")
        return {
            "coverage_evaluation": evaluation,
            "coverage_score": evaluation.coverage_score,
            "stop_reason": stop_reason,
            "current_node": "coverage_evaluator",
            "nodes_completed": completed,
        }

    async def gap_analyzer_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        evaluation = state.get("coverage_evaluation")
        if evaluation is None:
            completed.append("gap_analyzer")
            return {
                "identified_gaps": [],
                "current_node": "gap_analyzer",
                "nodes_completed": completed,
            }

        gaps, usage = await deps.gap_analyzer.analyze(
            main_question=state["question"],
            evaluation=evaluation,
            evidence_items=state.get("evidence_items", []),
            executed_queries=state.get("executed_queries", set()),
        )
        completed.append("gap_analyzer")
        tokens = state.get("total_tokens", 0) + (usage.total_tokens if usage else 0)
        return {
            "identified_gaps": gaps,
            "current_node": "gap_analyzer",
            "nodes_completed": completed,
            "total_tokens": tokens,
        }

    async def synthesize_node(state: ResearchState) -> dict[str, Any]:
        """Synthesize claims and detect contradictions from extracted evidence."""
        completed = list(state.get("nodes_completed", []))
        tokens = state.get("total_tokens", 0)
        claims = list(state.get("claims", []))
        consensus = list(state.get("consensus_findings", []))
        contradictions = list(state.get("contradictions", []))

        if deps.evidence_synthesizer is not None:
            syn_out, syn_usage = await deps.evidence_synthesizer.synthesize(
                main_question=state["question"],
                subquestions=state.get("subquestions", []),
                evidence_items=state.get("evidence_items", []),
            )
            claims = syn_out.claims
            consensus = syn_out.consensus_findings
            if syn_usage is not None:
                tokens += syn_usage.total_tokens

        if deps.contradiction_analyzer is not None:
            found_contradictions, con_usage = await deps.contradiction_analyzer.analyze(
                main_question=state["question"],
                evidence_items=state.get("evidence_items", []),
            )
            contradictions = found_contradictions
            if con_usage is not None:
                tokens += con_usage.total_tokens

        completed.append("synthesize")
        return {
            "claims": claims,
            "consensus_findings": consensus,
            "contradictions": contradictions,
            "synthesis_completed": True,
            "current_node": "synthesize",
            "nodes_completed": completed,
            "total_tokens": tokens,
        }

    async def verify_citations_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        if deps.citation_verifier is None:
            completed.append("citation_verifier")
            return {"current_node": "citation_verifier", "nodes_completed": completed}

        checks, summary = await deps.citation_verifier.verify_all(
            sources=state.get("deduplicated_sources", []),
            evidence_items=state.get("evidence_items", []),
            claims=state.get("claims", []),
        )
        completed.append("citation_verifier")
        return {
            "citation_checks": checks,
            "citation_summary": summary,
            "current_node": "citation_verifier",
            "nodes_completed": completed,
        }

    async def generate_report_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        if deps.report_generator is None:
            completed.append("report_generator")
            return {"current_node": "report_generator", "nodes_completed": completed}

        report, usage = await deps.report_generator.generate(
            question=state["question"],
            plan=state.get("research_plan"),
            sources=state.get("deduplicated_sources", []),
            evidence_count=len(state.get("evidence_items", [])),
            claims=state.get("claims", []),
            consensus_findings=state.get("consensus_findings", []),
            contradictions=state.get("contradictions", []),
            citation_checks=state.get("citation_checks", []),
            citation_summary=state.get("citation_summary")
            or __import__("app.schemas.report", fromlist=["CitationSummary"]).CitationSummary(),
            coverage=state.get("coverage_evaluation"),
            iterations_completed=state.get("iteration_count", 0),
            stop_reason=state.get("stop_reason"),
        )
        completed.append("report_generator")
        return {
            "report": report,
            "current_node": "report_generator",
            "nodes_completed": completed,
            "total_tokens": state.get("total_tokens", 0) + usage.total_tokens,
        }

    async def completion_handler_node(state: ResearchState) -> dict[str, Any]:
        completed = list(state.get("nodes_completed", []))
        completed.append("completion_handler")
        stop_reason = state.get("stop_reason")
        if state.get("is_cancelled", False):
            stop_reason = "user_cancelled"
        return {
            "stop_reason": stop_reason,
            "current_node": "completion_handler",
            "nodes_completed": completed,
        }

    graph = StateGraph(ResearchState)
    graph.add_node("research_planner", research_planner_node)
    graph.add_node("query_generator", query_generator_node)
    graph.add_node("search_executor", search_executor_node)
    graph.add_node("deduplicate_and_rank", deduplicate_and_rank_node)
    graph.add_node("evidence_extractor", evidence_extractor_node)
    graph.add_node("coverage_evaluator", coverage_evaluator_node)
    graph.add_node("gap_analyzer", gap_analyzer_node)
    graph.add_node("synthesize", synthesize_node)
    graph.add_node("citation_verifier", verify_citations_node)
    graph.add_node("report_generator", generate_report_node)
    graph.add_node("completion_handler", completion_handler_node)

    graph.add_edge(START, "research_planner")
    graph.add_conditional_edges(
        "research_planner",
        route_after_planner,
        {
            "query_generator": "query_generator",
            "completion_handler": "completion_handler",
        },
    )
    graph.add_edge("query_generator", "search_executor")
    graph.add_edge("search_executor", "deduplicate_and_rank")
    graph.add_edge("deduplicate_and_rank", "evidence_extractor")
    graph.add_edge("evidence_extractor", "coverage_evaluator")
    graph.add_conditional_edges(
        "coverage_evaluator",
        route_research_decision,
        {
            "gap_analyzer": "gap_analyzer",
            "synthesize": "synthesize",
            "completion_handler": "completion_handler",
        },
    )
    graph.add_edge("gap_analyzer", "query_generator")
    graph.add_edge("synthesize", "citation_verifier")
    graph.add_edge("citation_verifier", "report_generator")
    graph.add_edge("report_generator", "completion_handler")
    graph.add_edge("completion_handler", END)

    return graph.compile(checkpointer=checkpointer)
