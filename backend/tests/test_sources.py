"""Mocked unit tests for academic source clients and resilient HTTP transport."""

from datetime import date

import httpx
import pytest

from app.config import Settings
from app.sources.arxiv import ArxivClient
from app.sources.base import SearchFilters, SourceClientError, normalize_doi
from app.sources.crossref import CrossrefClient
from app.sources.http_client import ResilientSourceTransport
from app.sources.openalex import OpenAlexClient, reconstruct_abstract
from app.sources.semantic_scholar import SemanticScholarClient


def _source_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "_env_file": None,
        "environment": "test",
        "source_max_retries": 2,
        "source_cache_ttl_seconds": 60,
        "openalex_rate_limit_per_sec": 100.0,
        "semantic_scholar_rate_limit_per_sec": 100.0,
        "arxiv_rate_limit_per_sec": 100.0,
        "crossref_rate_limit_per_sec": 100.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_normalize_doi_and_reconstruct_abstract() -> None:
    """DOI normalization strips URL prefixes and lowercases; inverted index reconstructs text."""
    assert normalize_doi("https://doi.org/10.1145/358916.361990") == "10.1145/358916.361990"
    assert normalize_doi("http://dx.doi.org/10.1000/ABC") == "10.1000/abc"
    assert normalize_doi("not-a-doi") is None
    assert normalize_doi(None) is None

    inverted = {"Small": [0], "language": [1], "models": [2], "work": [3]}
    assert reconstruct_abstract(inverted) == "Small language models work"
    assert reconstruct_abstract(None) is None


async def test_transport_retries_429_and_caches_success() -> None:
    """429 triggers retry; subsequent identical request hits in-process cache."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        transport = ResilientSourceTransport(
            provider="test",
            rate_limit_per_sec=100.0,
            max_retries=2,
            cache_ttl_seconds=60,
            http_client=client,
        )
        r1 = await transport.get("https://example.org/api", cache_key="k1")
        r2 = await transport.get("https://example.org/api", cache_key="k1")

    assert r1 is not None and r1.json() == {"ok": True}
    assert r2 is not None and r2.json() == {"ok": True}
    assert calls == 2  # 1st failed 429, 2nd succeeded, 3rd served from cache


async def test_transport_does_not_retry_permanent_400() -> None:
    """Permanent 400 error raises SourceClientError immediately without retrying."""
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json={"error": "bad request"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        transport = ResilientSourceTransport(
            provider="test",
            rate_limit_per_sec=100.0,
            max_retries=3,
            http_client=client,
        )
        with pytest.raises(SourceClientError, match="HTTP 400"):
            await transport.get("https://example.org/bad")

    assert calls == 1


async def test_openalex_search_get_and_normalize() -> None:
    """OpenAlexClient searches, fetches by ID, handles 404, and normalizes works."""
    sample_work = {
        "id": "https://openalex.org/W12345",
        "title": "Small Language Models at the Edge",
        "doi": "https://doi.org/10.1000/SLM-EDGE",
        "publication_year": 2024,
        "publication_date": "2024-05-01",
        "cited_by_count": 42,
        "type": "article",
        "abstract_inverted_index": {"Edge": [0], "inference": [1], "is": [2], "fast.": [3]},
        "authorships": [{"author": {"display_name": "Jane Doe", "orcid": "0000-0001"}}],
        "primary_location": {
            "landing_page_url": "https://example.org/slm",
            "source": {"display_name": "NeurIPS"},
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/works":
            return httpx.Response(200, json={"results": [sample_work]})
        if request.url.path == "/works/W12345":
            return httpx.Response(200, json=sample_work)
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        oa = OpenAlexClient(_source_settings(openalex_email="dev@example.com"), http_client=client)
        results = await oa.search_normalized(
            "small language models",
            SearchFilters(limit=5, date_from=date(2023, 1, 1)),
        )
        single = await oa.get_paper("W12345")
        missing = await oa.get_paper("W99999")

    assert len(results) == 1
    assert results[0].provider == "openalex"
    assert results[0].doi == "10.1000/slm-edge"
    assert results[0].abstract == "Edge inference is fast."
    assert results[0].authors[0].name == "Jane Doe"
    assert results[0].has_abstract is True
    assert single is not None and single.provider_id == "W12345"
    assert missing is None


async def test_semantic_scholar_search_and_optional_api_key() -> None:
    """SemanticScholarClient sends x-api-key only when configured and normalizes results."""
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.url.path.endswith("/paper/search"):
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "paperId": "s2-abc",
                            "title": "Local LLM Benchmarks",
                            "abstract": "We benchmark quantized models.",
                            "year": 2024,
                            "publicationDate": "2024-03-15",
                            "authors": [{"name": "Alex Smith"}],
                            "venue": "ICLR",
                            "citationCount": 15,
                            "externalIds": {"DOI": "10.1000/S2", "ArXiv": "2403.0001"},
                            "url": "https://semanticscholar.org/paper/s2-abc",
                            "publicationTypes": ["Conference"],
                        }
                    ]
                },
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        s2_unauth = SemanticScholarClient(_source_settings(), http_client=client)
        res_unauth = await s2_unauth.search_normalized("local llm")
        assert "x-api-key" not in seen_headers[0]
        assert res_unauth[0].provider_ids == {"semantic_scholar": "s2-abc", "arxiv": "2403.0001"}

        s2_auth = SemanticScholarClient(
            _source_settings(semantic_scholar_api_key="secret-s2-key"),
            http_client=client,
        )
        await s2_auth.search("local llm")
        assert seen_headers[1]["x-api-key"] == "secret-s2-key"
        assert await s2_auth.get_paper("missing") is None


async def test_arxiv_search_date_filter_and_invalid_xml() -> None:
    """ArxivClient parses Atom XML, filters by date, and rejects malformed XML."""
    atom_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
      <entry>
        <id>http://arxiv.org/abs/2401.12345v1</id>
        <published>2024-01-20T00:00:00Z</published>
        <title>Efficient Edge Transformers</title>
        <summary>Quantization reduces memory footprint.</summary>
        <author><name>Sam Lee</name></author>
        <arxiv:doi>10.1000/arxiv-1</arxiv:doi>
      </entry>
      <entry>
        <id>http://arxiv.org/abs/2019.00001v1</id>
        <published>2019-06-01T00:00:00Z</published>
        <title>Older Paper</title>
        <summary>Old summary.</summary>
      </entry>
    </feed>"""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=atom_xml)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        arxiv = ArxivClient(_source_settings(), http_client=client)
        results = await arxiv.search_normalized(
            "edge transformers",
            SearchFilters(date_from=date(2023, 1, 1)),
        )
        single = await arxiv.get_paper("2401.12345v1")

    assert len(results) == 1
    assert results[0].provider_id == "2401.12345v1"
    assert results[0].doi == "10.1000/arxiv-1"
    assert results[0].publication_type == "preprint"
    assert single is not None and single.provider_id == "2401.12345v1"

    def bad_xml_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<feed><broken>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad_xml_handler)) as client:
        arxiv_bad = ArxivClient(_source_settings(), http_client=client)
        with pytest.raises(SourceClientError, match="Invalid XML"):
            await arxiv_bad.search("anything")


async def test_crossref_search_and_doi_resolution() -> None:
    """CrossrefClient resolves DOIs, strips JATS tags from abstracts, and handles 404."""
    work_payload = {
        "DOI": "10.1000/TEST-DOI",
        "title": ["Local AI Deployment Cost Analysis"],
        "abstract": (
            "<jats:p>We evaluate <jats:italic>local</jats:italic> inference costs.</jats:p>"
        ),
        "author": [{"given": "Ada", "family": "Lovelace"}],
        "issued": {"date-parts": [[2024, 8, 10]]},
        "container-title": ["Journal of AI Systems"],
        "is-referenced-by-count": 9,
        "type": "journal-article",
        "URL": "https://doi.org/10.1000/TEST-DOI",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/works":
            return httpx.Response(200, json={"message": {"items": [work_payload]}})
        if request.url.path == "/works/10.1000/test-doi":
            return httpx.Response(200, json={"message": work_payload})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        cr = CrossrefClient(_source_settings(crossref_email="dev@example.com"), http_client=client)
        results = await cr.search_normalized("local ai cost")
        resolved = await cr.get_paper("https://doi.org/10.1000/TEST-DOI")
        missing = await cr.get_paper("10.1000/missing")

    assert len(results) == 1
    assert results[0].abstract == "We evaluate local inference costs."
    assert results[0].authors[0].name == "Ada Lovelace"
    assert results[0].citation_count == 9
    assert resolved is not None and resolved.provider_id == "10.1000/test-doi"
    assert missing is None
