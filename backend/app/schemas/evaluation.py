"""Pydantic schemas for Phase 8 heuristic coverage evaluation and gap analysis."""

from typing import Literal

from pydantic import BaseModel, Field

CoverageStatus = Literal["covered", "partial", "uncovered"]


class SubquestionCoverage(BaseModel):
    """Heuristic coverage status for a single research subquestion."""

    subquestion_index: int
    question_text: str
    evidence_count: int = 0
    unique_source_count: int = 0
    status: CoverageStatus = "uncovered"
    notes: str = ""


class CoverageEvaluation(BaseModel):
    """Deterministic heuristic evaluation of collected evidence coverage.

    Note: coverage_score is a heuristic indicator of subquestion coverage,
    NOT a measure of scientific confidence or truth.
    """

    coverage_score: float = Field(..., ge=0.0, le=1.0)
    coverage_threshold: float = Field(..., ge=0.0, le=1.0)
    is_sufficient: bool
    total_subquestions: int
    covered_count: int
    partial_count: int
    uncovered_count: int
    total_relevant_evidence: int
    unique_sources_count: int
    subquestion_results: list[SubquestionCoverage]
    is_heuristic: bool = True


class ResearchGap(BaseModel):
    """Characterized evidence gap for an uncovered or partially covered subquestion."""

    subquestion_index: int
    gap_description: str = Field(..., min_length=5, max_length=1000)
    evidence_type_needed: Literal["empirical", "theoretical", "review", "benchmark", "survey"] = (
        "empirical"
    )
    suggested_query_directions: list[str] = Field(..., min_length=1, max_length=5)


class GapAnalysisOutput(BaseModel):
    """Structured LLM output for gap characterization."""

    gaps: list[ResearchGap] = Field(default_factory=list)
