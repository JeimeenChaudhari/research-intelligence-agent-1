"""Pydantic request and response schemas for research session endpoints."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ResearchCreateRequest(BaseModel):
    """Request payload for POST /api/v1/research."""

    question: str = Field(..., min_length=10, max_length=2000)
    depth: Literal["standard"] = "standard"
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def validate_date_range(self) -> "ResearchCreateRequest":
        """Ensure date_to is not earlier than date_from when both are provided."""
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("date_to must be greater than or equal to date_from")
        return self


class ResearchCreateResponse(BaseModel):
    """Response payload for POST /api/v1/research (202 Accepted)."""

    model_config = ConfigDict(from_attributes=True)

    session_id: UUID
    status: str
    created_at: datetime
    question: str
    depth: str


class ResearchSummaryItem(BaseModel):
    """Summary item in GET /api/v1/research history response."""

    model_config = ConfigDict(from_attributes=True)

    session_id: UUID
    question: str
    depth: str
    status: str
    created_at: datetime
    completed_at: datetime | None = None
    total_sources: int
    coverage_score: float | None = None


class ResearchListResponse(BaseModel):
    """Paginated response for GET /api/v1/research."""

    items: list[ResearchSummaryItem]
    total: int
    page: int
    page_size: int


class ResearchDetailResponse(BaseModel):
    """Detailed response for GET /api/v1/research/{session_id}."""

    model_config = ConfigDict(from_attributes=True)

    session_id: UUID
    question: str
    depth: str
    date_from: date | None = None
    date_to: date | None = None
    status: str
    cancellation_requested: bool
    current_node: str | None = None
    iteration_count: int
    total_sources: int
    coverage_score: float | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error_message: str | None = None
    agent_version: str | None = None


class ResearchProgressResponse(BaseModel):
    """Response payload for GET /api/v1/research/{session_id}/progress."""

    session_id: UUID
    status: str
    current_node: str | None = None
    iteration_count: int
    max_iterations: int
    total_sources: int
    coverage_score: float | None = None
    coverage_threshold: float
    cancellation_requested: bool
    nodes_completed: list[str] = Field(default_factory=list)


class ResearchCancelResponse(BaseModel):
    """Response payload for POST /api/v1/research/{session_id}/cancel."""

    session_id: UUID
    status: str
    message: str


class SubquestionResponse(BaseModel):
    """Subquestion item returned by GET /api/v1/research/{session_id}/plan."""

    id: UUID
    question_text: str
    order_index: int
    is_covered: bool
    evidence_count: int
    coverage_notes: str | None = None


class ResearchPlanResponse(BaseModel):
    """Response payload for GET /api/v1/research/{session_id}/plan."""

    plan_id: UUID
    session_id: UUID
    main_question: str
    research_objectives: list[str]
    scope: str | None = None
    comparison_dimensions: list[str] = Field(default_factory=list)
    research_strategy: str | None = None
    potential_gaps: list[str] = Field(default_factory=list)
    subquestions: list[SubquestionResponse] = Field(default_factory=list)


class SourceSummaryResponse(BaseModel):
    """Summary source item returned by GET /api/v1/research/{session_id}/sources."""

    source_id: UUID
    title: str
    authors: list[dict[str, str | None]] = Field(default_factory=list)
    publication_year: int | None = None
    doi: str | None = None
    venue: str | None = None
    url: str | None = None
    citation_count: int | None = None
    publication_type: str | None = None
    relevance_score: float | None = None
    has_abstract: bool
    primary_provider: str | None = None
    providers: list[str] = Field(default_factory=list)


class SourceListResponse(BaseModel):
    """Paginated response for GET /api/v1/research/{session_id}/sources."""

    items: list[SourceSummaryResponse]
    total: int
    page: int
    page_size: int


class SourceDetailResponse(SourceSummaryResponse):
    """Detailed source payload for GET /api/v1/research/{session_id}/sources/{source_id}."""

    session_id: UUID
    abstract: str | None = None
    relevance_factors: dict[str, float] | None = None
    metadata_completeness: float | None = None
