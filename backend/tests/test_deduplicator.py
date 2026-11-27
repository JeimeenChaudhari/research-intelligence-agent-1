"""Tests for deterministic source deduplication."""

from app.retrieval.deduplicator import deduplicate_sources
from app.sources.base import AuthorInfo, NormalizedSource


def _make_source(**overrides: object) -> NormalizedSource:
    defaults: dict[str, object] = {
        "provider": "openalex",
        "provider_id": "W1",
        "title": "Small Language Models for Local Inference",
        "abstract": None,
        "authors": [AuthorInfo(name="Jane Doe")],
        "publication_year": 2024,
        "doi": None,
        "metadata_completeness": 0.5,
        "provider_ids": {"openalex": "W1"},
    }
    defaults.update(overrides)
    return NormalizedSource(**defaults)  # type: ignore[arg-type]


def test_deduplicate_by_doi_merges_and_prefers_higher_completeness() -> None:
    """Two sources with the same DOI merge, keeping richer metadata and all provider IDs."""
    s1 = _make_source(
        provider="openalex",
        provider_id="W1",
        doi="10.1000/slm",
        abstract=None,
        metadata_completeness=0.57,
        provider_ids={"openalex": "W1"},
    )
    s2 = _make_source(
        provider="semantic_scholar",
        provider_id="S2-1",
        doi="10.1000/slm",
        abstract="Detailed abstract from Semantic Scholar.",
        has_abstract=True,
        metadata_completeness=0.86,
        provider_ids={"semantic_scholar": "S2-1"},
    )

    deduped = deduplicate_sources([s1, s2])
    assert len(deduped) == 1
    assert deduped[0].provider == "semantic_scholar"
    assert deduped[0].abstract == "Detailed abstract from Semantic Scholar."
    assert deduped[0].provider_ids == {"openalex": "W1", "semantic_scholar": "S2-1"}


def test_deduplicate_by_title_year_and_first_author() -> None:
    """Sources without DOI match on normalized title + year + first author last name."""
    s1 = _make_source(
        provider="arxiv",
        provider_id="2401.0001",
        title="Efficient Edge Models: A Survey!",
        authors=[AuthorInfo(name="John Smith")],
        publication_year=2024,
        provider_ids={"arxiv": "2401.0001"},
    )
    s2 = _make_source(
        provider="semantic_scholar",
        provider_id="S2-99",
        title="efficient edge models a survey",
        authors=[AuthorInfo(name="Smith, John")],
        publication_year=2024,
        provider_ids={"semantic_scholar": "S2-99"},
    )

    deduped = deduplicate_sources([s1, s2])
    assert len(deduped) == 1
    assert deduped[0].provider_ids == {"arxiv": "2401.0001", "semantic_scholar": "S2-99"}


def test_deduplicate_avoids_false_positive_on_different_year_or_author() -> None:
    """Papers with identical titles but different years or authors stay distinct."""
    s1 = _make_source(
        provider="openalex",
        provider_id="W1",
        title="Neural Scaling Laws",
        authors=[AuthorInfo(name="Alice Brown")],
        publication_year=2022,
        provider_ids={"openalex": "W1"},
    )
    s2 = _make_source(
        provider="arxiv",
        provider_id="2401.9999",
        title="Neural Scaling Laws",
        authors=[AuthorInfo(name="Bob Green")],
        publication_year=2024,
        provider_ids={"arxiv": "2401.9999"},
    )

    deduped = deduplicate_sources([s1, s2])
    assert len(deduped) == 2
