"""Semantic Scholar academic source client."""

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

_S2_BASE_URL = "https://api.semanticscholar.org/graph/v1"
_S2_FIELDS = (
    "paperId,title,abstract,year,publicationDate,authors,venue,"
    "citationCount,externalIds,url,publicationTypes"
)


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


class SemanticScholarClient(BaseSourceClient):
    """Client for the Semantic Scholar Academic Graph API.

    Uses the unauthenticated tier by default; if SEMANTIC_SCHOLAR_API_KEY is
    configured in the environment, automatically attaches x-api-key headers.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = settings.semantic_scholar_api_key.get_secret_value().strip()
        self._transport = ResilientSourceTransport(
            provider=self.provider_name,
            rate_limit_per_sec=settings.semantic_scholar_rate_limit_per_sec,
            timeout_seconds=settings.source_request_timeout_seconds,
            max_retries=settings.source_max_retries,
            cache_ttl_seconds=settings.source_cache_ttl_seconds,
            http_client=http_client,
        )

    @property
    def provider_name(self) -> str:
        return "semantic_scholar"

    def _headers(self) -> dict[str, str]:
        if self._api_key:
            return {"x-api-key": self._api_key}
        return {}

    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        """Search Semantic Scholar papers by query string and optional date filters."""
        active_filters = filters or SearchFilters()
        params: dict[str, Any] = {
            "query": query,
            "limit": active_filters.limit,
            "fields": _S2_FIELDS,
        }
        if active_filters.date_from or active_filters.date_to:
            start = active_filters.date_from.year if active_filters.date_from else ""
            end = active_filters.date_to.year if active_filters.date_to else ""
            params["year"] = f"{start}-{end}"

        cache_key = f"s2:search:{query}:{active_filters.model_dump_json()}"
        response = await self._transport.get(
            f"{_S2_BASE_URL}/paper/search",
            params=params,
            headers=self._headers(),
            cache_key=cache_key,
        )
        assert response is not None
        data = response.json()
        results = data.get("data", [])

        raw_items: list[RawResult] = []
        for item in results:
            paper_id = item.get("paperId")
            if not paper_id:
                continue
            raw_items.append(
                RawResult(
                    provider=self.provider_name,
                    provider_id=paper_id,
                    source_url=item.get("url"),
                    payload=item,
                )
            )
        return raw_items

    async def get_paper(self, provider_id: str) -> RawResult | None:
        """Fetch a single Semantic Scholar paper by paperId."""
        if not provider_id.strip():
            return None
        response = await self._transport.get(
            f"{_S2_BASE_URL}/paper/{provider_id.strip()}",
            params={"fields": _S2_FIELDS},
            headers=self._headers(),
            cache_key=f"s2:paper:{provider_id.strip()}",
            allow_404=True,
        )
        if response is None:
            return None
        payload = response.json()
        paper_id = payload.get("paperId") or provider_id.strip()
        return RawResult(
            provider=self.provider_name,
            provider_id=paper_id,
            source_url=payload.get("url"),
            payload=payload,
        )

    def normalize(self, raw: RawResult) -> NormalizedSource:
        """Normalize a Semantic Scholar paper payload into NormalizedSource."""
        payload = raw.payload
        title = clean_text(payload.get("title")) or "Untitled"
        abstract = clean_text(payload.get("abstract"))
        external_ids = payload.get("externalIds") or {}
        doi = normalize_doi(external_ids.get("DOI"))

        authors: list[AuthorInfo] = []
        for author in payload.get("authors") or []:
            name = clean_text(author.get("name"))
            if name:
                authors.append(AuthorInfo(name=name))

        pub_year = payload.get("year")
        pub_date = _parse_date(payload.get("publicationDate"))
        venue = clean_text(payload.get("venue"))
        url = payload.get("url") or raw.source_url
        pub_types = payload.get("publicationTypes") or []
        pub_type = pub_types[0].lower() if pub_types else None

        completeness = compute_completeness(
            title=title,
            abstract=abstract,
            authors=authors,
            publication_year=pub_year,
            doi=doi,
            venue=venue,
            url=url,
        )

        provider_ids: dict[str, str] = {self.provider_name: raw.provider_id}
        if external_ids.get("ArXiv"):
            provider_ids["arxiv"] = str(external_ids["ArXiv"])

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
            citation_count=payload.get("citationCount"),
            publication_type=pub_type,
            has_abstract=abstract is not None,
            has_doi=doi is not None,
            metadata_completeness=completeness,
            provider_ids=provider_ids,
            raw_metadata=payload,
        )
