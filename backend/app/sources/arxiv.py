"""arXiv academic preprint source client."""

import xml.etree.ElementTree as ET
from datetime import date

import httpx

from app.config import Settings
from app.sources.base import (
    AuthorInfo,
    BaseSourceClient,
    NormalizedSource,
    RawResult,
    SearchFilters,
    SourceClientError,
    clean_text,
    compute_completeness,
    normalize_doi,
)
from app.sources.http_client import ResilientSourceTransport

_ARXIV_BASE_URL = "https://export.arxiv.org/api/query"
_ATOM_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def _extract_arxiv_id(raw_id: str | None) -> str | None:
    if not raw_id:
        return None
    tail = raw_id.rstrip("/").split("/")[-1]
    return tail or None


def _parse_date(value: str | None) -> tuple[date | None, int | None]:
    if not value:
        return None, None
    try:
        parsed = date.fromisoformat(value[:10])
        return parsed, parsed.year
    except ValueError:
        return None, None


class ArxivClient(BaseSourceClient):
    """Client for the arXiv Atom API."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._transport = ResilientSourceTransport(
            provider=self.provider_name,
            rate_limit_per_sec=settings.arxiv_rate_limit_per_sec,
            timeout_seconds=settings.source_request_timeout_seconds,
            max_retries=settings.source_max_retries,
            cache_ttl_seconds=settings.source_cache_ttl_seconds,
            http_client=http_client,
        )

    @property
    def provider_name(self) -> str:
        return "arxiv"

    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        """Search arXiv preprints using the Atom query API."""
        active_filters = filters or SearchFilters()
        params = {
            "search_query": f"all:{query}",
            "start": 0,
            "max_results": active_filters.limit,
            "sortBy": "relevance",
            "sortOrder": "descending",
        }
        cache_key = f"arxiv:search:{query}:{active_filters.model_dump_json()}"
        response = await self._transport.get(
            _ARXIV_BASE_URL,
            params=params,
            cache_key=cache_key,
        )
        assert response is not None
        entries = self._parse_feed(response.text)

        if active_filters.date_from or active_filters.date_to:
            filtered: list[RawResult] = []
            for entry in entries:
                pub_date, _ = _parse_date(entry.payload.get("published"))
                if pub_date is None:
                    continue
                if active_filters.date_from and pub_date < active_filters.date_from:
                    continue
                if active_filters.date_to and pub_date > active_filters.date_to:
                    continue
                filtered.append(entry)
            return filtered
        return entries

    async def get_paper(self, provider_id: str) -> RawResult | None:
        """Fetch a single arXiv paper by arXiv ID (e.g. '2401.12345')."""
        clean_id = _extract_arxiv_id(provider_id)
        if not clean_id:
            return None
        response = await self._transport.get(
            _ARXIV_BASE_URL,
            params={"id_list": clean_id},
            cache_key=f"arxiv:paper:{clean_id}",
        )
        assert response is not None
        entries = self._parse_feed(response.text)
        return entries[0] if entries else None

    def normalize(self, raw: RawResult) -> NormalizedSource:
        """Normalize an arXiv Atom entry payload into NormalizedSource."""
        payload = raw.payload
        title = clean_text(payload.get("title")) or "Untitled"
        abstract = clean_text(payload.get("summary"))
        doi = normalize_doi(payload.get("doi"))

        authors = [AuthorInfo(name=name) for name in payload.get("authors", []) if name]
        pub_date, pub_year = _parse_date(payload.get("published"))
        url = payload.get("url") or raw.source_url
        venue = "arXiv"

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
            citation_count=None,
            publication_type="preprint",
            has_abstract=abstract is not None,
            has_doi=doi is not None,
            metadata_completeness=completeness,
            provider_ids={self.provider_name: raw.provider_id},
            raw_metadata=payload,
        )

    def _parse_feed(self, xml_text: str) -> list[RawResult]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            raise SourceClientError(self.provider_name, "Invalid XML response") from exc

        results: list[RawResult] = []
        for entry in root.findall("atom:entry", _ATOM_NS):
            raw_id = entry.findtext("atom:id", default="", namespaces=_ATOM_NS)
            arxiv_id = _extract_arxiv_id(raw_id)
            if not arxiv_id:
                continue

            title = clean_text(entry.findtext("atom:title", default="", namespaces=_ATOM_NS))
            summary = clean_text(entry.findtext("atom:summary", default="", namespaces=_ATOM_NS))
            published = entry.findtext("atom:published", default="", namespaces=_ATOM_NS)
            doi = entry.findtext("arxiv:doi", default="", namespaces=_ATOM_NS) or None

            authors: list[str] = []
            for author_el in entry.findall("atom:author", _ATOM_NS):
                name = clean_text(author_el.findtext("atom:name", default="", namespaces=_ATOM_NS))
                if name:
                    authors.append(name)

            payload = {
                "id": raw_id,
                "arxiv_id": arxiv_id,
                "title": title,
                "summary": summary,
                "published": published,
                "doi": doi,
                "authors": authors,
                "url": raw_id or f"https://arxiv.org/abs/{arxiv_id}",
            }
            results.append(
                RawResult(
                    provider=self.provider_name,
                    provider_id=arxiv_id,
                    source_url=payload["url"],
                    payload=payload,
                )
            )
        return results
