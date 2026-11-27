"""Deterministic heuristic research coverage evaluator.

All scores produced here are heuristic indicators of subquestion coverage,
not scientifically validated measures of evidence quality or truth.
"""

from app.schemas.evaluation import CoverageEvaluation, CoverageStatus, SubquestionCoverage
from app.schemas.evidence import ExtractedEvidence


def evaluate_coverage(
    *,
    subquestions: list[str],
    evidence_items: list[ExtractedEvidence],
    coverage_threshold: float = 0.70,
    min_evidence_relevance: float = 0.50,
) -> CoverageEvaluation:
    """Deterministically evaluate subquestion coverage from extracted evidence."""
    if not subquestions:
        return CoverageEvaluation(
            coverage_score=0.0,
            coverage_threshold=coverage_threshold,
            is_sufficient=False,
            total_subquestions=0,
            covered_count=0,
            partial_count=0,
            uncovered_count=0,
            total_relevant_evidence=0,
            unique_sources_count=0,
            subquestion_results=[],
        )

    relevant_items = [
        e for e in evidence_items if e.is_relevant and e.relevance_score >= min_evidence_relevance
    ]
    unique_sources = {e.source_key for e in relevant_items}

    subq_results: list[SubquestionCoverage] = []
    covered_count = 0
    partial_count = 0
    uncovered_count = 0

    for idx, q_text in enumerate(subquestions):
        matching = [e for e in relevant_items if e.subquestion_index == idx]
        unique_for_subq = {e.source_key for e in matching}
        count = len(matching)

        status: CoverageStatus
        if count >= 2:
            status = "covered"
            covered_count += 1
            notes = (
                f"Heuristic: {count} relevant evidence items from {len(unique_for_subq)} source(s)."
            )
        elif count == 1:
            status = "partial"
            partial_count += 1
            notes = "Heuristic: only 1 relevant evidence item; additional corroboration needed."
        else:
            status = "uncovered"
            uncovered_count += 1
            notes = "Heuristic: no relevant evidence extracted yet."

        subq_results.append(
            SubquestionCoverage(
                subquestion_index=idx,
                question_text=q_text,
                evidence_count=count,
                unique_source_count=len(unique_for_subq),
                status=status,
                notes=notes,
            )
        )

    total = len(subquestions)
    score = round((covered_count + 0.5 * partial_count) / total, 4)

    return CoverageEvaluation(
        coverage_score=score,
        coverage_threshold=coverage_threshold,
        is_sufficient=score >= coverage_threshold,
        total_subquestions=total,
        covered_count=covered_count,
        partial_count=partial_count,
        uncovered_count=uncovered_count,
        total_relevant_evidence=len(relevant_items),
        unique_sources_count=len(unique_sources),
        subquestion_results=subq_results,
    )
