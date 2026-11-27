"""Base contract and shared normalized schemas for academic source clients."""

import re
from abc import ABC, abstractmethod
from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from app.exceptions import AppError

_DOI_PREFIX_RE = re.compile(r"^https?://(?:dx\.)?doi\.org/", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")


class SourceClientError(AppError):
    """Raised when an academic source provider fails."""

    def __init__(self, provider: str, message: str, *, status_code: int = 502) -> None:
        super().__init__(
            f"[{provider}] {message}",
            status_code=status_code,
            title="Source Provider Error",
        )
        self.provider = provider


class SearchFilters(BaseModel):
    """Optional filters passed to academic search providers."""

    limit: int = Field(default=10, ge=1, le=50)
    date_from: date | None = None
    date_to: date | None = None


class AuthorInfo(BaseModel):
    """Normalized author representation."""

    name: str
    orcid: str | None = None


class RawResult(BaseModel):
    """Unnormalized provider payload with provenance."""

    provider: str
    provider_id: str
    source_url: str | None = None
    payload: dict[str, Any]


class NormalizedSource(BaseModel):
    """Shared normalized academic paper schema across all providers."""

    provider: str
    provider_id: str
    title: str
    abstract: str | None = None
    authors: list[AuthorInfo] = Field(default_factory=list)
    publication_year: int | None = None
    publication_date: date | None = None
    doi: str | None = None
    venue: str | None = None
    url: str | None = None
    citation_count: int | None = None
    publication_type: str | None = None

    has_abstract: bool = False
    has_doi: bool = False
    metadata_completeness: float = Field(default=0.0, ge=0.0, le=1.0)
    provider_ids: dict[str, str] = Field(default_factory=dict)
    raw_metadata: dict[str, Any] = Field(default_factory=dict)


def normalize_doi(doi: str | None) -> str | None:
    """Normalize a DOI string to lowercase '10.xxxx/...' or return None."""
    if not doi:
        return None
    cleaned = _DOI_PREFIX_RE.sub("", doi.strip()).strip().lower()
    if not cleaned or not cleaned.startswith("10."):
        return None
    return cleaned


def clean_text(text: str | None) -> str | None:
    """Collapse excessive whitespace and return None for empty strings."""
    if not text:
        return None
    cleaned = _WHITESPACE_RE.sub(" ", text).strip()
    return cleaned or None


def compute_completeness(
    *,
    title: str | None,
    abstract: str | None,
    authors: list[AuthorInfo],
    publication_year: int | None,
    doi: str | None,
    venue: str | None,
    url: str | None,
) -> float:
    """Compute a heuristic metadata completeness score in [0.0, 1.0]."""
    checks = [
        bool(title),
        bool(abstract),
        len(authors) > 0,
        publication_year is not None,
        bool(doi),
        bool(venue),
        bool(url),
    ]
    return round(sum(checks) / len(checks), 2)


class BaseSourceClient(ABC):
    """Interface contract that every academic source client must implement."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical provider identifier (e.g. 'openalex')."""

    @abstractmethod
    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        """Search the provider and return raw results."""

    @abstractmethod
    async def get_paper(self, provider_id: str) -> RawResult | None:
        """Retrieve a single paper by provider-specific ID, or None if not found."""

    @abstractmethod
    def normalize(self, raw: RawResult) -> NormalizedSource:
        """Convert a RawResult into the shared NormalizedSource schema."""

    async def search_normalized(
        self, query: str, filters: SearchFilters | None = None
    ) -> list[NormalizedSource]:
        """Convenience helper returning normalized results from search()."""
        raw_results = await self.search(query, filters=filters)
        return [self.normalize(item) for item in raw_results]
