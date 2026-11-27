"""Tests for Phase 11 Citation Verification, Report Generation, and /evidence & /report APIs."""

import json
from types import SimpleNamespace
from typing import Any

import httpx
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.citations.verifier import CitationVerifier
from app.config import Settings
from app.reports.generator import ReportGenerator
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.report_repository import ReportRepository
from app.repositories.research_session import ResearchSessionRepository
from app.repositories.source_repository import SourceRepository
from app.schemas.evidence import ExtractedEvidence
from app.schemas.retrieval import RankedSource
from app.schemas.synthesis import SynthesizedClaim
from app.services.llm import LLMClient
from app.sources.base import AuthorInfo, NormalizedSource
from app.sources.crossref import CrossrefClient


def _source(
    pid: str,
    *,
    title: str = "Small Language Models at the Edge",
    doi: str | None = "10.1000/slm-edge",
    year: int = 2024,
    author: str = "Jane Doe",
) -> NormalizedSource:
    return NormalizedSource(
        provider="openalex",
        provider_id=pid,
        title=title,
        abstract="We evaluate quantized SLMs locally.",
        authors=[AuthorInfo(name=author)],
        publication_year=year,
        doi=doi,
        has_abstract=True,
        has_doi=doi is not None,
        metadata_completeness=0.9,
        provider_ids={"openalex": pid},
    )


def _ev(key: str) -> ExtractedEvidence:
    return ExtractedEvidence(
        source_key=key,
        source_title="Small Language Models at the Edge",
        subquestion_index=0,
        key_findings="4-bit quantization cuts VRAM by 50%.",
        evidence_type="empirical",
        relevance_score=0.9,
        relevance_explanation="Relevant.",
        extraction_confidence="high",
        is_relevant=True,
    )


async def test_citation_verifier_all_statuses() -> None:
    """CitationVerifier distinguishes all 5 citation verification statuses."""
    cr_work_verified = {
        "DOI": "10.1000/slm-edge",
        "title": ["Small Language Models at the Edge"],
        "author": [{"given": "Jane", "family": "Doe"}],
        "issued": {"date-parts": [[2024]]},
    }
    cr_work_mismatch = {
        "DOI": "10.1000/mismatch",
        "title": ["Completely Different Title"],
        "author": [{"given": "Bob", "family": "Smith"}],
        "issued": {"date-parts": [[2019]]},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/works/10.1000/slm-edge":
            return httpx.Response(200, json={"message": cr_work_verified})
        if request.url.path == "/works/10.1000/mismatch":
            return httpx.Response(200, json={"message": cr_work_mismatch})
        return httpx.Response(404)

    settings = Settings(
        _env_file=None,
        environment="test",
        crossref_rate_limit_per_sec=100.0,
        source_max_retries=0,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        cr = CrossrefClient(settings, http_client=http_client)
        verifier = CitationVerifier(crossref_client=cr)

        sources = [
            _source("W1", doi="10.1000/slm-edge"),
            _source("W2", doi="10.1000/mismatch"),
            _source("W3", doi="10.1000/unresolved"),
            _source("W4", doi="not-a-valid-doi"),
        ]
        evidence = [_ev("openalex:W1"), _ev("openalex:W2"), _ev("openalex:W3"), _ev("openalex:W4")]
        claims = [
            SynthesizedClaim(
                claim_text="SLMs reduce VRAM usage via quantization.",
                claim_type="consensus",
                supporting_evidence_keys=[
                    "openalex:W1",
                    "openalex:W2",
                    "openalex:W3",
                    "openalex:W4",
                    "openalex:MISSING",
                ],
                confidence="supported",
            )
        ]

        checks, summary = await verifier.verify_all(
            sources=sources,
            evidence_items=evidence,
            claims=claims,
        )

    by_key = {c.source_key: c for c in checks}
    assert by_key["openalex:W1"].status == "verified"
    assert by_key["openalex:W2"].status == "partially_supported"
    assert by_key["openalex:W3"].status == "unverified"
    assert by_key["openalex:W4"].status == "invalid"
    assert by_key["openalex:MISSING"].status == "unsupported"
    assert summary.total == 5
    assert summary.verified == 1
    assert summary.unverified == 1
    assert summary.unsupported == 1


async def test_report_generator_disclosures_and_real_references() -> None:
    """ReportGenerator maps references to real sources and always injects disclosures."""
    narrative_payload = {
        "title": "Local AI with Small Language Models",
        "executive_summary": "SLMs provide viable local inference under tight VRAM budgets.",
        "methodology_summary": "Multi-provider academic search across OpenAlex and arXiv.",
        "process_summary": "Completed 2 research iterations.",
        "key_findings": [
            {
                "subquestion": "What VRAM do SLMs need?",
                "finding": "4-bit 7B models fit within 6GB VRAM.",
                "confidence": "supported",
            }
        ],
        "research_gaps": ["Limited standardized energy benchmarks."],
        "limitations": "Small sample of benchmark papers.",
        "conclusion": "SLMs are practical for local deployment.",
        "recommendations": ["Use 4-bit quantization for 6-8GB GPUs."],
    }
    settings = Settings(_env_file=None, environment="test", gemini_api_key="test-key")
    resp = SimpleNamespace(
        text=json.dumps(narrative_payload),
        usage_metadata=SimpleNamespace(
            prompt_token_count=30, candidates_token_count=40, total_token_count=70
        ),
    )

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            return resp

    llm = LLMClient(settings, client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())))
    generator = ReportGenerator(llm)

    sources = [_source("W1", doi="10.1000/slm-edge")]
    evidence = [_ev("openalex:W1")]
    claims = [
        SynthesizedClaim(
            claim_text="4-bit quantization fits 7B models in 6GB VRAM.",
            claim_type="consensus",
            supporting_evidence_keys=["openalex:W1"],
            confidence="supported",
        )
    ]
    checks, summary = await CitationVerifier().verify_all(
        sources=sources,
        evidence_items=evidence,
        claims=claims,
    )
    report, usage = await generator.generate(
        question="Are SLMs suitable for local AI?",
        plan=None,
        sources=sources,
        evidence_count=1,
        claims=claims,
        consensus_findings=["Quantization reduces VRAM."],
        contradictions=[],
        citation_checks=checks,
        citation_summary=summary,
        coverage=None,
        iterations_completed=2,
        stop_reason="max_iterations_reached",
    )

    assert usage.total_tokens == 70
    assert len(report.references) == 1
    assert report.references[0].source_key == "openalex:W1"
    assert "abstracts only" in report.limitations.lower()
    assert "max_iterations_reached" in report.limitations
    assert "unverified" in report.limitations.lower()


async def test_report_repository_and_evidence_report_endpoints(
    db_session: AsyncSession,
    db_client: AsyncClient,
) -> None:
    """ReportRepository persists reports and GET /evidence & /report endpoints work."""
    session_repo = ResearchSessionRepository(db_session)
    session = await session_repo.create(question="Are SLMs suitable for local AI?")

    src = _source("W1", doi="10.1000/slm-edge")
    saved_sources = await SourceRepository(db_session).save_ranked_sources(
        session.id,
        [RankedSource(source=src, relevance_score=0.9, relevance_factors={"query_match": 0.9})],
    )
    source_id_map = {"openalex:W1": saved_sources[0].id}

    ev = _ev("openalex:W1")
    await EvidenceRepository(db_session).save_evidence_items(
        session_id=session.id,
        items=[ev],
        source_id_map=source_id_map,
    )

    # Check /evidence endpoint
    ev_resp = await db_client.get(f"/api/v1/research/{session.id}/evidence")
    assert ev_resp.status_code == 200
    assert ev_resp.json()["total"] == 1

    # Report not generated yet -> 404
    rep_missing = await db_client.get(f"/api/v1/research/{session.id}/report")
    assert rep_missing.status_code == 404

    # Save citation checks + report
    checks, summary = await CitationVerifier().verify_all(
        sources=[src], evidence_items=[ev], claims=[]
    )
    rep_repo = ReportRepository(db_session)
    await rep_repo.save_citation_checks(
        session_id=session.id, checks=checks, source_id_map=source_id_map
    )

    from app.schemas.report import ReportReferenceEntry, ResearchReportOutput

    report_out = ResearchReportOutput(
        title="SLM Report",
        executive_summary="Executive summary text for local SLMs.",
        research_question=session.question,
        methodology_summary="Multi-provider search.",
        process_summary="1 iteration.",
        key_findings=[],
        limitations="This analysis is based on paper abstracts only.",
        conclusion="SLMs work well locally.",
        references=[
            ReportReferenceEntry(
                ref_id="1",
                source_key="openalex:W1",
                title=src.title,
                authors="Jane Doe",
                year=2024,
                doi=src.doi,
                citation_status="unverified",
            )
        ],
        citation_summary=summary,
    )
    await rep_repo.save_report(session_id=session.id, report=report_out)

    rep_resp = await db_client.get(f"/api/v1/research/{session.id}/report")
    assert rep_resp.status_code == 200
    assert rep_resp.json()["title"] == "SLM Report"

    # Failed session -> GET /report returns 409 Conflict
    failed_session = await session_repo.create(question="Failed research session test")
    await session_repo.update_status(failed_session.id, "failed", error_message="boom")
    rep_failed = await db_client.get(f"/api/v1/research/{failed_session.id}/report")
    assert rep_failed.status_code == 409
