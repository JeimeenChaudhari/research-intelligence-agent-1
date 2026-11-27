"""Deterministic, explainable heuristic relevance ranker.

Note: Relevance scores produced here are heuristic indicators used to prioritize
abstracts for evidence extraction. They are NOT scientifically validated measures.
"""

import math
import re
from datetime import UTC, datetime

from app.schemas.retrieval import RankedSource
from app.sources.base import NormalizedSource

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "to",
    "in",
    "for",
    "on",
    "with",
    "by",
    "is",
    "are",
    "how",
    "what",
    "why",
    "which",
    "do",
    "does",
    "than",
    "more",
}

# Documented heuristic scoring weights (must sum to 1.0)
SCORE_WEIGHTS: dict[str, float] = {
    "query_match": 0.35,
    "subquestion_match": 0.25,
    "recency": 0.20,
    "citation": 0.10,
    "completeness": 0.10,
}


def _tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    return {t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS and len(t) > 1}


def _token_overlap_score(query_tokens: set[str], doc_tokens: set[str]) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    overlap = len(query_tokens & doc_tokens)
    return min(1.0, overlap / len(query_tokens))


def _recency_score(publication_year: int | None, current_year: int) -> float:
    if publication_year is None:
        return 0.5
    age = max(0, current_year - publication_year)
    if age == 0:
        return 1.0
    if age >= 10:
        return 0.4
    return round(1.0 - (age / 10.0) * 0.6, 4)


def _citation_score(citation_count: int | None) -> float:
    if citation_count is None or citation_count <= 0:
        return 0.0
    return round(min(1.0, math.log1p(citation_count) / math.log1p(1000)), 4)


def rank_sources(
    sources: list[NormalizedSource],
    *,
    main_question: str,
    subquestions: list[str] | None = None,
    current_year: int | None = None,
) -> list[RankedSource]:
    """Score and rank deduplicated sources deterministically (highest score first)."""
    if not sources:
        return []

    year_now = current_year or datetime.now(UTC).year
    main_tokens = _tokenize(main_question)
    subq_token_sets = [_tokenize(sq) for sq in (subquestions or [])]

    ranked: list[RankedSource] = []
    for source in sources:
        doc_tokens = _tokenize(f"{source.title} {source.abstract or ''}")
        query_match = round(_token_overlap_score(main_tokens, doc_tokens), 4)

        best_subq_score = 0.0
        best_subq_idx: int | None = None
        for idx, sq_tokens in enumerate(subq_token_sets):
            score = _token_overlap_score(sq_tokens, doc_tokens)
            if score > best_subq_score:
                best_subq_score = score
                best_subq_idx = idx
        best_subq_score = round(best_subq_score, 4)

        recency = _recency_score(source.publication_year, year_now)
        citation = _citation_score(source.citation_count)
        completeness = round(source.metadata_completeness, 4)

        raw_score = (
            SCORE_WEIGHTS["query_match"] * query_match
            + SCORE_WEIGHTS["subquestion_match"] * best_subq_score
            + SCORE_WEIGHTS["recency"] * recency
            + SCORE_WEIGHTS["citation"] * citation
            + SCORE_WEIGHTS["completeness"] * completeness
        )
        if not source.has_abstract:
            raw_score *= 0.8

        final_score = round(min(1.0, max(0.0, raw_score)), 4)
        ranked.append(
            RankedSource(
                source=source,
                relevance_score=final_score,
                relevance_factors={
                    "query_match": query_match,
                    "subquestion_match": best_subq_score,
                    "recency": recency,
                    "citation": citation,
                    "completeness": completeness,
                    "abstract_penalty_applied": 1.0 if not source.has_abstract else 0.0,
                },
                best_subquestion_index=best_subq_idx,
            )
        )

    ranked.sort(key=lambda item: item.relevance_score, reverse=True)
    return ranked
