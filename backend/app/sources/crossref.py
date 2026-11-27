"""Crossref academic metadata and DOI resolution client."""

import re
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

_CROSSREF_BASE_URL = "https://api.crossref.org"
_XML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_jats(text: str | None) -> str | None:
    if not text:
        return None
    return clean_text(_XML_TAG_RE.sub(" ", text))


def _extract_date(payload: dict[str, Any]) -> tuple[date | None, int | None]:
    for key in ("published-print", "published-online", "issued", "created"):
        part = payload.get(key) or {}
        date_parts = part.get("date-parts") or []
        if date_parts and date_parts[0]:
            nums = date_parts[0]
            year = int(nums[0])
            month = int(nums[1]) if len(nums) >= 2 else 1
            day = int(nums[2]) if len(nums) >= 3 else 1
            try:
                return date(year, month, day), year
            except ValueError:
                return None, year
    return None, None


class CrossrefClient(BaseSourceClient):
    """Client for the Crossref Works API (search and DOI resolution)."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._email = settings.crossref_email.strip()
        self._transport = ResilientSourceTransport(
            provider=self.provider_name,
            rate_limit_per_sec=settings.crossref_rate_limit_per_sec,
            timeout_seconds=settings.source_request_timeout_seconds,
            max_retries=settings.source_max_retries,
            cache_ttl_seconds=settings.source_cache_ttl_seconds,
            http_client=http_client,
        )

    @property
    def provider_name(self) -> str:
        return "crossref"

    def _headers(self) -> dict[str, str]:
        if self._email:
            return {"User-Agent": f"ResearchIntelligenceAgent/0.1 (mailto:{self._email})"}
        return {"User-Agent": "ResearchIntelligenceAgent/0.1"}

    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        """Search Crossref works by query string and optional date filters."""
        active_filters = filters or SearchFilters()
        params: dict[str, Any] = {
            "query": query,
            "rows": active_filters.limit,
        }
        filter_parts: list[str] = []
        if active_filters.date_from:
            filter_parts.append(f"from-pub-date:{active_filters.date_from.isoformat()}")
        if active_filters.date_to:
            filter_parts.append(f"until-pub-date:{active_filters.date_to.isoformat()}")
        if filter_parts:
            params["filter"] = ",".join(filter_parts)

        cache_key = f"crossref:search:{query}:{active_filters.model_dump_json()}"
        response = await self._transport.get(
            f"{_CROSSREF_BASE_URL}/works",
            params=params,
            headers=self._headers(),
            cache_key=cache_key,
        )
        assert response is not None
        message = response.json().get("message") or {}
        items = message.get("items") or []

        raw_items: list[RawResult] = []
        for item in items:
            doi = normalize_doi(item.get("DOI"))
            if not doi:
                continue
            raw_items.append(
                RawResult(
                    provider=self.provider_name,
                    provider_id=doi,
                    source_url=item.get("URL") or f"https://doi.org/{doi}",
                    payload=item,
                )
            )
        return raw_items

    async def get_paper(self, provider_id: str) -> RawResult | None:
        """Resolve a DOI via Crossref /works/{doi}. Returns None if not found."""
        doi = normalize_doi(provider_id)
        if not doi:
            return None
        response = await self._transport.get(
            f"{_CROSSREF_BASE_URL}/works/{doi}",
            headers=self._headers(),
            cache_key=f"crossref:doi:{doi}",
            allow_404=True,
        )
        if response is None:
            return None
        payload = response.json().get("message") or {}
        return RawResult(
            provider=self.provider_name,
            provider_id=doi,
            source_url=payload.get("URL") or f"https://doi.org/{doi}",
            payload=payload,
        )

    def normalize(self, raw: RawResult) -> NormalizedSource:
        """Normalize a Crossref work payload into NormalizedSource."""
        payload = raw.payload
        titles = payload.get("title") or []
        title = clean_text(titles[0]) if titles else None
        title = title or "Untitled"

        abstract = _strip_jats(payload.get("abstract"))
        doi = normalize_doi(payload.get("DOI") or raw.provider_id)

        authors: list[AuthorInfo] = []
        for author in payload.get("author") or []:
            given = clean_text(author.get("given")) or ""
            family = clean_text(author.get("family")) or ""
            full_name = clean_text(f"{given} {family}") or clean_text(author.get("name"))
            if full_name:
                authors.append(AuthorInfo(name=full_name, orcid=author.get("ORCID")))

        pub_date, pub_year = _extract_date(payload)
        container = payload.get("container-title") or []
        venue = clean_text(container[0]) if container else None
        url = payload.get("URL") or raw.source_url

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
            citation_count=payload.get("is-referenced-by-count"),
            publication_type=payload.get("type"),
            has_abstract=abstract is not None,
            has_doi=doi is not None,
            metadata_completeness=completeness,
            provider_ids={self.provider_name: raw.provider_id},
            raw_metadata=payload,
        )
