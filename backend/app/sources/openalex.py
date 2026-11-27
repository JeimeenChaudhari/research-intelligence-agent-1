"""OpenAlex academic source client."""

from datetime import date
from typing import Any

import httpx

from app.config import Settings
from app.sources.base import (
    AuthorInfo,
    BaseSourceClient,
    NormalizedSource,
    RawResult,
    SearchFilters,
    clean_text,
    compute_completeness,
    normalize_doi,
)
from app.sources.http_client import ResilientSourceTransport

_OPENALEX_BASE_URL = "https://api.openalex.org"


def reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str | None:
    """Reconstruct plain-text abstract from OpenAlex's inverted index format."""
    if not inverted_index:
        return None
    positioned_words: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        for pos in positions:
            positioned_words.append((pos, word))
    if not positioned_words:
        return None
    positioned_words.sort(key=lambda item: item[0])
    return clean_text(" ".join(word for _, word in positioned_words))


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


class OpenAlexClient(BaseSourceClient):
    """Client for the OpenAlex Works API."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._email = settings.openalex_email.strip()
        self._transport = ResilientSourceTransport(
            provider=self.provider_name,
            rate_limit_per_sec=settings.openalex_rate_limit_per_sec,
            timeout_seconds=settings.source_request_timeout_seconds,
            max_retries=settings.source_max_retries,
            cache_ttl_seconds=settings.source_cache_ttl_seconds,
            http_client=http_client,
        )

    @property
    def provider_name(self) -> str:
        return "openalex"

    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        """Search OpenAlex works by query string and optional date filters."""
        active_filters = filters or SearchFilters()
        params: dict[str, Any] = {
            "search": query,
            "per-page": active_filters.limit,
        }
        filter_parts: list[str] = []
        if active_filters.date_from:
            filter_parts.append(f"from_publication_date:{active_filters.date_from.isoformat()}")
        if active_filters.date_to:
            filter_parts.append(f"to_publication_date:{active_filters.date_to.isoformat()}")
        if filter_parts:
            params["filter"] = ",".join(filter_parts)
        if self._email:
            params["mailto"] = self._email

        cache_key = f"openalex:search:{query}:{active_filters.model_dump_json()}"
        response = await self._transport.get(
            f"{_OPENALEX_BASE_URL}/works",
            params=params,
            cache_key=cache_key,
        )
        assert response is not None
        data = response.json()
        results = data.get("results", [])

        raw_items: list[RawResult] = []
        for item in results:
            work_id = _extract_openalex_id(item.get("id"))
            if not work_id:
                continue
            raw_items.append(
                RawResult(
                    provider=self.provider_name,
                    provider_id=work_id,
                    source_url=item.get("id"),
                    payload=item,
                )
            )
        return raw_items

    async def get_paper(self, provider_id: str) -> RawResult | None:
        """Fetch a single OpenAlex work by ID (e.g. 'W2741809807')."""
        clean_id = _extract_openalex_id(provider_id)
        if not clean_id:
            return None
        params = {"mailto": self._email} if self._email else None
        response = await self._transport.get(
            f"{_OPENALEX_BASE_URL}/works/{clean_id}",
            params=params,
            cache_key=f"openalex:work:{clean_id}",
            allow_404=True,
        )
        if response is None:
            return None
        payload = response.json()
        return RawResult(
            provider=self.provider_name,
            provider_id=clean_id,
            source_url=payload.get("id"),
            payload=payload,
        )

    def normalize(self, raw: RawResult) -> NormalizedSource:
        """Normalize an OpenAlex work payload into NormalizedSource."""
        payload = raw.payload
        title = clean_text(payload.get("title")) or "Untitled"
        abstract = reconstruct_abstract(payload.get("abstract_inverted_index"))
        doi = normalize_doi(payload.get("doi"))

        authors: list[AuthorInfo] = []
        for authorship in payload.get("authorships") or []:
            author_obj = authorship.get("author") or {}
            name = clean_text(author_obj.get("display_name"))
            if name:
                authors.append(AuthorInfo(name=name, orcid=author_obj.get("orcid")))

        pub_year = payload.get("publication_year")
        pub_date = _parse_date(payload.get("publication_date"))

        primary_location = payload.get("primary_location") or {}
        source_obj = primary_location.get("source") or {}
        venue = clean_text(source_obj.get("display_name"))
        url = (
            primary_location.get("landing_page_url")
            or payload.get("doi")
            or payload.get("id")
            or raw.source_url
        )

        completeness = compute_completeness(
            title=title,
            abstract=abstract,
            authors=authors,
            publication_year=pub_year,
            doi=doi,
            venue=venue,
            url=url,
        )

        return NormalizedSource(
            provider=self.provider_name,
            provider_id=raw.provider_id,
            title=title,
            abstract=abstract,
            authors=authors,
            publication_year=pub_year,
            publication_date=pub_date,
            doi=doi,
            venue=venue,
            url=url,
            citation_count=payload.get("cited_by_count"),
            publication_type=payload.get("type"),
            has_abstract=abstract is not None,
            has_doi=doi is not None,
            metadata_completeness=completeness,
            provider_ids={self.provider_name: raw.provider_id},
            raw_metadata=payload,
        )


def _extract_openalex_id(raw_id: str | None) -> str | None:
    if not raw_id:
        return None
    return raw_id.rstrip("/").split("/")[-1] or None
