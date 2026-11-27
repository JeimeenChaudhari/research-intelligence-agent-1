"""Typed state schema for the LangGraph research workflow."""

from typing import Any, TypedDict

from app.schemas.evaluation import CoverageEvaluation, ResearchGap
from app.schemas.evidence import ExtractedEvidence
from app.schemas.planner import ResearchPlanOutput
from app.schemas.report import CitationCheckResult, CitationSummary, ResearchReportOutput
from app.schemas.retrieval import PlannedSearchQuery, QueryExecutionResult, RankedSource
from app.schemas.synthesis import DetectedContradiction, SynthesizedClaim
from app.sources.base import NormalizedSource


class ResearchState(TypedDict, total=False):
    """Typed state passed between LangGraph StateGraph nodes."""

    # Identity & input
    session_id: str
    question: str
    depth: str
    date_from: str | None
    date_to: str | None

    # Planning & queries
    research_plan: ResearchPlanOutput | None
    subquestions: list[str]
    pending_queries: list[PlannedSearchQuery]
    executed_queries: set[tuple[str, str]]
    query_executions: list[QueryExecutionResult]

    # Sources & evidence
    raw_sources: list[NormalizedSource]
    deduplicated_sources: list[NormalizedSource]
    ranked_sources: list[RankedSource]
    evidence_items: list[ExtractedEvidence]
    extracted_source_keys: set[str]

    # Evaluation & gaps
    coverage_evaluation: CoverageEvaluation | None
    coverage_score: float
    identified_gaps: list[ResearchGap]

    # Synthesis & report
    claims: list[SynthesizedClaim]
    consensus_findings: list[str]
    contradictions: list[DetectedContradiction]
    citation_checks: list[CitationCheckResult]
    citation_summary: CitationSummary | None
    report: ResearchReportOutput | None
    synthesis_completed: bool
    report_data: dict[str, Any] | None

    # Deterministic control flow
    iteration_count: int
    max_iterations: int
    max_sources: int
    coverage_threshold: float
    consecutive_empty_iterations: int
    started_at_monotonic: float
    timeout_seconds: int
    is_cancelled: bool
    stop_reason: str | None

    # Telemetry
    current_node: str
    nodes_completed: list[str]
    total_tokens: int
    errors: list[str]
