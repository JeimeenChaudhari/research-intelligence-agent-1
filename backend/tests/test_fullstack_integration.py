"""Phase 13 full-stack backend integration test (API -> LangGraph -> DB -> Inspection APIs)."""

import json
from types import SimpleNamespace
from typing import Any
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.citations.verifier import CitationVerifier
from app.config import Settings
from app.reports.generator import ReportGenerator
from app.research.graph import ResearchGraphDeps
from app.research.nodes.contradiction_analyzer import ContradictionAnalyzer
from app.research.nodes.evidence_extractor import EvidenceExtractor
from app.research.nodes.evidence_synthesizer import EvidenceSynthesizer
from app.research.nodes.gap_analyzer import GapAnalyzer
from app.research.nodes.planner import ResearchPlanner
from app.research.nodes.query_generator import QueryGenerator
from app.research.nodes.search_executor import SearchExecutor
from app.research.workflow import run_research_workflow
from app.services.llm import LLMClient
from app.sources.base import (
    AuthorInfo,
    BaseSourceClient,
    NormalizedSource,
    RawResult,
    SearchFilters,
)


class _StubClient(BaseSourceClient):
    def __init__(self, items: list[NormalizedSource]) -> None:
        self._items = items

    @property
    def provider_name(self) -> str:
        return "openalex"

    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        return []

    async def get_paper(self, provider_id: str) -> RawResult | None:
        return None

    def normalize(self, raw: RawResult) -> NormalizedSource:
        raise NotImplementedError

    async def search_normalized(
        self, query: str, filters: SearchFilters | None = None
    ) -> list[NormalizedSource]:
        return list(self._items)


async def test_end_to_end_api_workflow_persists_all_artifacts(
    db_engine: AsyncEngine,
    db_client: AsyncClient,
) -> None:
    """Submitting research populates /plan, /sources, /evidence, and /report."""
    create_resp = await db_client.post(
        "/api/v1/research",
        json={"question": "Are SLMs suitable for local AI inference?"},
    )
    assert create_resp.status_code == 202
    session_id = UUID(create_resp.json()["session_id"])

    settings = Settings(
        _env_file=None,
        environment="test",
        gemini_api_key="test-key",
        gemini_model="gemini-2.0-flash",
    )
    payloads = [
        # 1. Planner
        {
            "main_question": "Are SLMs suitable for local AI inference?",
            "research_objectives": ["Evaluate SLM performance and hardware"],
            "scope": "Open-weight local models (2022-2026)",
            "subquestions": [
                {
                    "question_text": "How do SLMs perform on reasoning benchmarks?",
                    "rationale": "Capability.",
                    "expected_evidence_type": "benchmark",
                    "initial_queries": ["SLM benchmark"],
                },
                {
                    "question_text": "What VRAM do local SLMs require?",
                    "rationale": "Hardware.",
                    "expected_evidence_type": "empirical",
                    "initial_queries": ["SLM VRAM"],
                },
            ],
            "comparison_dimensions": ["accuracy", "vram"],
            "search_keywords": ["SLM"],
            "required_evidence": ["benchmark"],
            "suggested_sources": ["openalex"],
            "date_relevance": "2022-2026",
            "research_strategy": "Search benchmarks and hardware.",
        },
        # 2-5. Evidence extraction for 4 sources
        *[
            {
                "research_objective": "Evaluate SLMs",
                "methodology": "Benchmark",
                "dataset_or_setting": "MMLU",
                "key_findings": f"Finding {i}",
                "limitations": None,
                "supporting_passage": f"Passage {i}",
                "evidence_type": "benchmark",
                "relevance_score": 0.9,
                "relevance_explanation": "Relevant.",
                "extraction_confidence": "high",
                "is_relevant": True,
            }
            for i in range(4)
        ],
        # 6. Synthesizer
        {
            "claims": [
                {
                    "claim_text": "Quantized SLMs run effectively within 6GB VRAM.",
                    "claim_type": "consensus",
                    "supporting_evidence_keys": ["openalex:W1", "openalex:W3"],
                    "confidence": "supported",
                }
            ],
            "consensus_findings": ["4-bit quantization reduces VRAM significantly."],
        },
        # 7. Contradiction analyzer
        {"contradictions": []},
        # 8. Report generator
        {
            "title": "SLMs for Local AI Applications",
            "executive_summary": "SLMs are practical for local deployment on consumer GPUs.",
            "methodology_summary": "Multi-provider academic search.",
            "process_summary": "1 iteration completed.",
            "key_findings": [
                {
                    "subquestion": "Hardware requirements",
                    "finding": "4-bit 7B fits in 6GB VRAM.",
                    "confidence": "supported",
                }
            ],
            "research_gaps": ["Limited mobile NPU benchmarks."],
            "limitations": "Small test sample.",
            "conclusion": "SLMs are suitable for local privacy-preserving AI.",
            "recommendations": ["Use 4-bit quantization."],
        },
    ]
    queue = list(payloads)

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            item = queue.pop(0)
            return SimpleNamespace(
                text=json.dumps(item),
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10, candidates_token_count=10, total_token_count=20
                ),
            )

    llm = LLMClient(settings, client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())))
    sources = [
        NormalizedSource(
            provider="openalex",
            provider_id="W1",
            title="SLM Reasoning Benchmark 1",
            abstract="Reasoning benchmark results for SLMs.",
            authors=[AuthorInfo(name="Jane Doe")],
            publication_year=2025,
            doi="10.1000/w1",
            has_abstract=True,
            has_doi=True,
            metadata_completeness=0.9,
            provider_ids={"openalex": "W1"},
        ),
        NormalizedSource(
            provider="openalex",
            provider_id="W2",
            title="SLM Reasoning Benchmark 2",
            abstract="Reasoning benchmark comparison on MMLU.",
            authors=[AuthorInfo(name="Alex Smith")],
            publication_year=2025,
            has_abstract=True,
            metadata_completeness=0.8,
            provider_ids={"openalex": "W2"},
        ),
        NormalizedSource(
            provider="openalex",
            provider_id="W3",
            title="Local SLM VRAM Requirements 1",
            abstract="VRAM hardware requirements for local SLMs.",
            authors=[AuthorInfo(name="Sam Lee")],
            publication_year=2025,
            has_abstract=True,
            metadata_completeness=0.8,
            provider_ids={"openalex": "W3"},
        ),
        NormalizedSource(
            provider="openalex",
            provider_id="W4",
            title="Local SLM VRAM Requirements 2",
            abstract="Quantized VRAM hardware benchmarks.",
            authors=[AuthorInfo(name="Pat Kim")],
            publication_year=2025,
            has_abstract=True,
            metadata_completeness=0.8,
            provider_ids={"openalex": "W4"},
        ),
    ]
    client = _StubClient(sources)
    deps = ResearchGraphDeps(
        planner=ResearchPlanner(llm),
        query_generator=QueryGenerator(llm),
        search_executor=SearchExecutor({"openalex": client}),
        evidence_extractor=EvidenceExtractor(llm, concurrency=1),
        gap_analyzer=GapAnalyzer(llm),
        source_clients={"openalex": client},
        evidence_synthesizer=EvidenceSynthesizer(llm),
        contradiction_analyzer=ContradictionAnalyzer(llm),
        citation_verifier=CitationVerifier(),
        report_generator=ReportGenerator(llm),
    )

    factory = async_sessionmaker(bind=db_engine, class_=AsyncSession, expire_on_commit=False)
    await run_research_workflow(
        session_id=session_id,
        settings=settings,
        session_factory=factory,
        deps=deps,
    )

    prog = await db_client.get(f"/api/v1/research/{session_id}/progress")
    assert prog.status_code == 200
    assert prog.json()["status"] == "completed"

    plan_resp = await db_client.get(f"/api/v1/research/{session_id}/plan")
    assert plan_resp.status_code == 200
    assert len(plan_resp.json()["subquestions"]) == 2

    src_resp = await db_client.get(f"/api/v1/research/{session_id}/sources")
    assert src_resp.status_code == 200
    assert src_resp.json()["total"] == 4

    ev_resp = await db_client.get(f"/api/v1/research/{session_id}/evidence")
    assert ev_resp.status_code == 200
    assert ev_resp.json()["total"] == 4

    rep_resp = await db_client.get(f"/api/v1/research/{session_id}/report")
    assert rep_resp.status_code == 200
    assert rep_resp.json()["title"] == "SLMs for Local AI Applications"
    assert len(rep_resp.json()["references"]) == 2
