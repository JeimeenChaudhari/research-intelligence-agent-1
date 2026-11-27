"""6-stage deterministic + best-effort Crossref citation verifier."""

import re

import structlog

from app.schemas.evidence import ExtractedEvidence
from app.schemas.report import CitationCheckResult, CitationStatus, CitationSummary
from app.schemas.synthesis import SynthesizedClaim
from app.sources.base import NormalizedSource
from app.sources.crossref import CrossrefClient

logger = structlog.get_logger(__name__)

_DOI_REGEX = re.compile(r"^10\.\d{4,9}/[-._;()/:A-Za-z0-9]+$")


def _normalize_title(title: str | None) -> str:
    if not title:
        return ""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def _titles_match(a: str | None, b: str | None) -> bool:
    na, nb = _normalize_title(a), _normalize_title(b)
    if not na or not nb:
        return False
    return na == nb or na in nb or nb in na


def _first_author_match(src: NormalizedSource, resolved: NormalizedSource) -> bool | None:
    if not src.authors or not resolved.authors:
        return None
    a = src.authors[0].name.lower().split()[-1]
    b = resolved.authors[0].name.lower().split()[-1]
    return a == b


class CitationVerifier:
    """Verifies citations against the session dataset and (optionally) Crossref."""

    def __init__(self, crossref_client: CrossrefClient | None = None) -> None:
        self._crossref = crossref_client

    async def verify_all(
        self,
        *,
        sources: list[NormalizedSource],
        evidence_items: list[ExtractedEvidence],
        claims: list[SynthesizedClaim],
        referenced_keys: list[str] | None = None,
    ) -> tuple[list[CitationCheckResult], CitationSummary]:
        """Run the 6-stage verification pipeline for all referenced sources."""
        source_map = {f"{s.provider}:{s.provider_id}": s for s in sources}
        if referenced_keys is None:
            keys_to_check = sorted(
                {k for claim in claims for k in claim.supporting_evidence_keys}
                or set(source_map.keys())
            )
        else:
            keys_to_check = list(dict.fromkeys(referenced_keys))

        evidence_keys = {e.source_key for e in evidence_items if e.is_relevant}
        results: list[CitationCheckResult] = []
        for key in keys_to_check:
            results.append(
                await self._verify_one(
                    source_key=key,
                    source=source_map.get(key),
                    has_relevant_evidence=key in evidence_keys,
                )
            )

        summary = CitationSummary(
            total=len(results),
            verified=sum(1 for r in results if r.status == "verified"),
            partially_supported=sum(1 for r in results if r.status == "partially_supported"),
            unverified=sum(1 for r in results if r.status == "unverified"),
            unsupported=sum(1 for r in results if r.status == "unsupported"),
            invalid=sum(1 for r in results if r.status == "invalid"),
        )
        return results, summary

    async def _verify_one(
        self,
        *,
        source_key: str,
        source: NormalizedSource | None,
        has_relevant_evidence: bool,
    ) -> CitationCheckResult:
        # Stage 2: Dataset existence
        if source is None:
            return CitationCheckResult(
                source_key=source_key,
                citation_text=source_key,
                exists_in_dataset=False,
                claim_supported=False,
                status="unsupported",
                notes="Source key does not exist in the retrieved session dataset.",
            )

        authors_str = ", ".join(a.name for a in source.authors[:3]) or "Unknown authors"
        citation_text = f"{authors_str} ({source.publication_year or 'n.d.'}). {source.title}"

        # Stage 1: DOI format check
        doi = source.doi
        doi_format_valid: bool | None = None
        if doi is not None:
            doi_format_valid = bool(_DOI_REGEX.match(doi.strip()))
            if not doi_format_valid:
                return CitationCheckResult(
                    source_key=source_key,
                    citation_text=citation_text,
                    doi_checked=doi,
                    exists_in_dataset=True,
                    doi_format_valid=False,
                    claim_supported=has_relevant_evidence,
                    status="invalid",
                    notes=f"Invalid DOI format: '{doi}'.",
                )

        # Stage 3 & 4: Best-effort Crossref resolution & metadata consistency
        doi_resolved: bool | None = None
        title_match: bool | None = None
        year_match: bool | None = None
        author_match: bool | None = None
        metadata_matches: bool | None = None

        if doi and doi_format_valid and self._crossref is not None:
            try:
                raw = await self._crossref.get_paper(doi)
                if raw is None:
                    doi_resolved = False
                else:
                    doi_resolved = True
                    resolved = self._crossref.normalize(raw)
                    title_match = _titles_match(source.title, resolved.title)
                    year_match = (
                        source.publication_year == resolved.publication_year
                        if source.publication_year and resolved.publication_year
                        else None
                    )
                    author_match = _first_author_match(source, resolved)
                    checks = [c for c in (title_match, year_match, author_match) if c is not None]
                    metadata_matches = all(checks) if checks else None
            except Exception as exc:
                logger.warning("Crossref DOI resolution failed", doi=doi, error=str(exc))
                doi_resolved = None

        # Stage 5 & 6: Honest status assignment
        status: CitationStatus
        if doi_resolved is True and metadata_matches is True and has_relevant_evidence:
            status = "verified"
            notes = "Source exists in dataset, DOI resolved via Crossref, and metadata matches."
        elif doi_resolved is True and metadata_matches is False:
            status = "partially_supported"
            notes = "DOI resolved via Crossref, but some metadata fields differed."
        elif not has_relevant_evidence:
            status = "partially_supported"
            notes = "Source exists in dataset, but lacks supporting relevant evidence."
        else:
            status = "unverified"
            notes = (
                "Source exists in dataset; DOI could not be externally resolved."
                if doi
                else "Source exists in dataset without a DOI."
            )

        return CitationCheckResult(
            source_key=source_key,
            citation_text=citation_text,
            doi_checked=doi,
            exists_in_dataset=True,
            doi_format_valid=doi_format_valid,
            doi_resolved=doi_resolved,
            metadata_matches=metadata_matches,
            title_match=title_match,
            year_match=year_match,
            author_match=author_match,
            claim_supported=has_relevant_evidence,
            status=status,
            notes=notes,
        )
