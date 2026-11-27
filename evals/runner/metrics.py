"""Deterministic evaluation metric computation for Research Intelligence Agent."""

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(slots=True)
class SessionEvalMetrics:
    """Measured deterministic metrics for a single evaluation run."""

    question_id: str
    category: str
    completed: bool
    sources_retrieved: int
    abstract_coverage_rate: float
    coverage_score: float
    citation_total: int
    citation_verified_rate: float
    dataset_existence_rate: float
    fabricated_source_count: int
    duration_seconds: float
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize metrics to a JSON-friendly dictionary."""
        return asdict(self)


def compute_session_metrics(
    *,
    question_id: str,
    category: str,
    completed: bool,
    sources: list[dict[str, Any]],
    coverage_score: float,
    citation_checks: list[dict[str, Any]],
    duration_seconds: float,
    error: str | None = None,
) -> SessionEvalMetrics:
    """Compute deterministic retrieval and citation quality metrics for one session."""
    total_sources = len(sources)
    with_abstract = sum(1 for s in sources if s.get("has_abstract"))
    abstract_rate = round(with_abstract / total_sources, 4) if total_sources > 0 else 0.0

    cit_total = len(citation_checks)
    verified = sum(1 for c in citation_checks if c.get("status") == "verified")
    in_dataset = sum(1 for c in citation_checks if c.get("exists_in_dataset"))
    fabricated = sum(1 for c in citation_checks if not c.get("exists_in_dataset"))

    return SessionEvalMetrics(
        question_id=question_id,
        category=category,
        completed=completed,
        sources_retrieved=total_sources,
        abstract_coverage_rate=abstract_rate,
        coverage_score=round(coverage_score, 4),
        citation_total=cit_total,
        citation_verified_rate=round(verified / cit_total, 4) if cit_total > 0 else 0.0,
        dataset_existence_rate=round(in_dataset / cit_total, 4) if cit_total > 0 else 1.0,
        fabricated_source_count=fabricated,
        duration_seconds=round(duration_seconds, 2),
        error=error,
    )


def aggregate_eval_metrics(results: list[SessionEvalMetrics]) -> dict[str, Any]:
    """Aggregate per-session metrics into summary statistics."""
    total = len(results)
    if total == 0:
        return {"total_questions": 0, "completion_rate": 0.0}

    completed = [r for r in results if r.completed]
    return {
        "total_questions": total,
        "completed_count": len(completed),
        "completion_rate": round(len(completed) / total, 4),
        "avg_sources_retrieved": round(
            sum(r.sources_retrieved for r in results) / total, 2
        ),
        "avg_coverage_score": round(
            sum(r.coverage_score for r in results) / total, 4
        ),
        "avg_dataset_existence_rate": round(
            sum(r.dataset_existence_rate for r in results) / total, 4
        ),
        "total_fabricated_sources": sum(r.fabricated_source_count for r in results),
        "avg_duration_seconds": round(
            sum(r.duration_seconds for r in results) / total, 2
        ),
    }
