"""Pydantic schemas for Phase 10 evidence synthesis and contradiction analysis."""

from typing import Literal

from pydantic import BaseModel, Field

ClaimType = Literal["consensus", "disputed", "synthesis", "inference", "gap"]
ClaimConfidence = Literal["supported", "partially_supported", "uncertain", "inferred"]
ContradictionType = Literal["direct", "partial", "methodological", "metric_difference"]


class SynthesizedClaim(BaseModel):
    """A synthesized claim grounded in one or more extracted evidence items."""

    claim_text: str = Field(..., min_length=10, max_length=2000)
    claim_type: ClaimType = "synthesis"
    supporting_evidence_keys: list[str] = Field(..., min_length=1)
    confidence: ClaimConfidence = "supported"
    uncertainty_note: str | None = None
    subquestion_index: int | None = None


class SynthesisOutput(BaseModel):
    """Structured LLM output for evidence synthesis."""

    claims: list[SynthesizedClaim] = Field(default_factory=list)
    consensus_findings: list[str] = Field(default_factory=list)
    overall_limitations_note: str | None = None


class DetectedContradiction(BaseModel):
    """A contradiction or disagreement detected between two evidence items."""

    evidence_a_key: str
    evidence_b_key: str
    contradiction_type: ContradictionType = "partial"
    aspect: str = Field(..., min_length=3, max_length=300)
    description: str = Field(..., min_length=10, max_length=1500)
    explanation: str = Field(..., min_length=10, max_length=1500)


class ContradictionAnalysisOutput(BaseModel):
    """Structured LLM output for contradiction detection."""

    contradictions: list[DetectedContradiction] = Field(default_factory=list)
