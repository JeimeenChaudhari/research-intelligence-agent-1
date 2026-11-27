"""Pydantic schemas for Phase 6 query generation, search execution, and ranking."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.sources.base import NormalizedSource

ProviderName = Literal["openalex", "semantic_scholar", "arxiv", "crossref"]


class PlannedSearchQuery(BaseModel):
    """A single search query targeted at a specific provider and subquestion."""

    query_text: str = Field(..., min_length=2, max_length=300)
    provider: ProviderName
    subquestion_index: int | None = None
    rationale: str = ""


class GeneratedQueriesOutput(BaseModel):
    """Structured LLM output for gap-targeted query refinement."""

    queries: list[str] = Field(..., min_length=1, max_length=8)


class QueryExecutionResult(BaseModel):
    """Execution telemetry for a single provider query."""

    query_text: str
    provider: str
    subquestion_index: int | None = None
    status: Literal["completed", "failed"]
    results_count: int = 0
    duration_ms: int = 0
    executed_at: datetime
    error_message: str | None = None


class RankedSource(BaseModel):
    """A deduplicated NormalizedSource with explainable heuristic relevance scores."""

    source: NormalizedSource
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    relevance_factors: dict[str, float]
    best_subquestion_index: int | None = None
