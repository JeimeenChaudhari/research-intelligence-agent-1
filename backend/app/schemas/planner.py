"""Pydantic schemas for the Phase 5 Research Planner."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

SourceProvider = Literal["openalex", "semantic_scholar", "arxiv", "crossref"]
EvidenceCategory = Literal["empirical", "theoretical", "review", "benchmark", "survey"]


class SubquestionPlan(BaseModel):
    """A single decomposed subquestion with initial search queries."""

    question_text: str = Field(..., min_length=10, max_length=500)
    rationale: str = Field(..., min_length=5, max_length=500)
    expected_evidence_type: EvidenceCategory = "empirical"
    initial_queries: list[str] = Field(..., min_length=1, max_length=5)


class ResearchPlanOutput(BaseModel):
    """Structured research plan validated from Gemini planner output."""

    main_question: str = Field(..., min_length=10, max_length=2000)
    research_objectives: list[str] = Field(..., min_length=1, max_length=8)
    scope: str = Field(..., min_length=10, max_length=1000)
    subquestions: list[SubquestionPlan] = Field(..., min_length=2, max_length=10)
    comparison_dimensions: list[str] = Field(default_factory=list)
    search_keywords: list[str] = Field(..., min_length=1, max_length=20)
    required_evidence: list[str] = Field(..., min_length=1, max_length=10)
    suggested_sources: list[SourceProvider] = Field(..., min_length=1, max_length=4)
    date_relevance: str = Field(..., min_length=3, max_length=500)
    research_strategy: str = Field(..., min_length=10, max_length=2000)
    potential_gaps: list[str] = Field(default_factory=list)

    is_ambiguous: bool = False
    ambiguity_notes: str | None = None
    clarification_questions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_distinct_subquestions(self) -> "ResearchPlanOutput":
        """Ensure generated subquestions are distinct and non-overlapping."""
        seen: set[str] = set()
        for subq in self.subquestions:
            normalized = " ".join(subq.question_text.lower().split())
            if normalized in seen:
                raise ValueError(f"Duplicate subquestion detected: {subq.question_text}")
            seen.add(normalized)
        return self
