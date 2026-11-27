"""Deterministic source deduplication across academic providers."""

import re

from app.sources.base import NormalizedSource

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]")
_SPACE_RE = re.compile(r"\s+")


def normalize_title_for_dedup(title: str) -> str:
    """Lowercase, strip punctuation, and collapse whitespace for title matching."""
    lowered = title.lower()
    stripped = _NON_ALNUM_RE.sub(" ", lowered)
    return _SPACE_RE.sub(" ", stripped).strip()


def _first_author_last_name(source: NormalizedSource) -> str | None:
    if not source.authors:
        return None
    name = source.authors[0].name.strip().lower()
    if "," in name:
        return name.split(",", 1)[0].strip() or None
    parts = name.split()
    return parts[-1] if parts else None


def _merge_sources(canonical: NormalizedSource, incoming: NormalizedSource) -> NormalizedSource:
    """Merge two NormalizedSource records, preferring higher metadata completeness."""
    if incoming.metadata_completeness > canonical.metadata_completeness:
        primary, secondary = incoming, canonical
    else:
        primary, secondary = canonical, incoming

    merged_provider_ids = {**secondary.provider_ids, **primary.provider_ids}
    merged_abstract = primary.abstract or secondary.abstract
    merged_doi = primary.doi or secondary.doi
    merged_venue = primary.venue or secondary.venue
    merged_url = primary.url or secondary.url
    merged_year = primary.publication_year or secondary.publication_year
    merged_date = primary.publication_date or secondary.publication_date
    merged_authors = primary.authors if primary.authors else secondary.authors
    merged_citations = (
        primary.citation_count if primary.citation_count is not None else secondary.citation_count
    )

    return primary.model_copy(
        update={
            "abstract": merged_abstract,
            "has_abstract": merged_abstract is not None,
            "doi": merged_doi,
            "has_doi": merged_doi is not None,
            "venue": merged_venue,
            "url": merged_url,
            "publication_year": merged_year,
            "publication_date": merged_date,
            "authors": merged_authors,
            "citation_count": merged_citations,
            "provider_ids": merged_provider_ids,
        }
    )


def deduplicate_sources(sources: list[NormalizedSource]) -> list[NormalizedSource]:
    """Deterministically deduplicate sources using priority:
    1. Exact normalized DOI
    2. Exact (provider, provider_id)
    3. Normalized title + publication_year + first author last name
    """
    deduped: list[NormalizedSource] = []
    doi_index: dict[str, int] = {}
    provider_index: dict[tuple[str, str], int] = {}
    title_index: dict[tuple[str, int | None, str | None], int] = {}

    for source in sources:
        matched_idx: int | None = None

        if source.doi and source.doi in doi_index:
            matched_idx = doi_index[source.doi]

        if matched_idx is None:
            for prov, pid in source.provider_ids.items():
                if (prov, pid) in provider_index:
                    matched_idx = provider_index[(prov, pid)]
                    break

        if matched_idx is None:
            norm_title = normalize_title_for_dedup(source.title)
            last_name = _first_author_last_name(source)
            if norm_title and source.publication_year is not None and last_name is not None:
                sig = (norm_title, source.publication_year, last_name)
                if sig in title_index:
                    matched_idx = title_index[sig]

        if matched_idx is None:
            idx = len(deduped)
            deduped.append(source)
            _index_source(idx, source, doi_index, provider_index, title_index)
        else:
            merged = _merge_sources(deduped[matched_idx], source)
            deduped[matched_idx] = merged
            _index_source(matched_idx, merged, doi_index, provider_index, title_index)

    return deduped


def _index_source(
    idx: int,
    source: NormalizedSource,
    doi_index: dict[str, int],
    provider_index: dict[tuple[str, str], int],
    title_index: dict[tuple[str, int | None, str | None], int],
) -> None:
    if source.doi:
        doi_index[source.doi] = idx
    for prov, pid in source.provider_ids.items():
        provider_index[(prov, pid)] = idx
    norm_title = normalize_title_for_dedup(source.title)
    last_name = _first_author_last_name(source)
    if norm_title and source.publication_year is not None and last_name is not None:
        title_index[(norm_title, source.publication_year, last_name)] = idx
