"""Pydantic schemas for Phase 7 abstract-only evidence extraction."""

from typing import Literal

from pydantic import BaseModel, Field

EvidenceType = Literal["empirical", "theoretical", "review", "benchmark", "survey", "opinion"]
ExtractionConfidence = Literal["high", "medium", "low"]


class LLMExtractedEvidence(BaseModel):
    """Structured evidence output returned by Gemini for a single paper abstract."""

    research_objective: str | None = None
    methodology: str | None = None
    dataset_or_setting: str | None = None
    key_findings: str = Field(..., min_length=5, max_length=2000)
    limitations: str | None = None
    supporting_passage: str | None = None
    evidence_type: EvidenceType = "empirical"
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    relevance_explanation: str = Field(..., min_length=5, max_length=1000)
    extraction_confidence: ExtractionConfidence = "medium"
    is_relevant: bool = True


class ExtractedEvidence(BaseModel):
    """Evidence item enriched with source provenance and missing-field tracking."""

    source_key: str  # e.g. "provider:provider_id" or DB source UUID string
    source_title: str
    subquestion_index: int | None = None

    research_objective: str | None = None
    methodology: str | None = None
    dataset_or_setting: str | None = None
    key_findings: str
    limitations: str | None = None
    supporting_passage: str | None = None
    evidence_type: EvidenceType
    relevance_score: float = Field(..., ge=0.0, le=1.0)
    relevance_explanation: str
    extraction_confidence: ExtractionConfidence
    is_relevant: bool

    has_missing_fields: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    extractor_model: str = ""
