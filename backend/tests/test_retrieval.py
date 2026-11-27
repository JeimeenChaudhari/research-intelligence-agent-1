"""Tests for Phase 6 query generation, search execution, ranking, and persistence."""

import json
from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.repositories.research_session import ResearchSessionRepository
from app.repositories.source_repository import SourceRepository
from app.research.nodes.query_generator import QueryGenerator
from app.research.nodes.search_executor import SearchExecutor
from app.retrieval.deduplicator import deduplicate_sources
from app.retrieval.ranker import SCORE_WEIGHTS, rank_sources
from app.schemas.planner import ResearchPlanOutput
from app.schemas.retrieval import PlannedSearchQuery
from app.services.llm import LLMClient
from app.sources.base import (
    AuthorInfo,
    BaseSourceClient,
    NormalizedSource,
    RawResult,
    SearchFilters,
    SourceClientError,
)


def _sample_plan() -> ResearchPlanOutput:
    return ResearchPlanOutput.model_validate(
        {
            "main_question": "Are SLMs suitable for local AI inference?",
            "research_objectives": ["Evaluate latency and accuracy of SLMs"],
            "scope": "2022-2026 open-weight models",
            "subquestions": [
                {
                    "question_text": "How do SLMs perform on reasoning benchmarks?",
                    "rationale": "Measures capability.",
                    "expected_evidence_type": "benchmark",
                    "initial_queries": ["small language models benchmark"],
                },
                {
                    "question_text": "What VRAM and hardware do local SLMs require?",
                    "rationale": "Measures cost/hardware.",
                    "expected_evidence_type": "empirical",
                    "initial_queries": ["local LLM VRAM quantization"],
                },
            ],
            "comparison_dimensions": ["accuracy", "latency"],
            "search_keywords": ["SLM", "local inference"],
            "required_evidence": ["benchmark scores"],
            "suggested_sources": ["openalex", "arxiv"],
            "date_relevance": "2022-2026",
            "research_strategy": "Search benchmarks then hardware.",
            "potential_gaps": [],
        }
    )


class _StubSourceClient(BaseSourceClient):
    def __init__(
        self,
        name: str,
        items: list[NormalizedSource] | None = None,
        *,
        fail: bool = False,
    ) -> None:
        self._name = name
        self._items = items or []
        self._fail = fail

    @property
    def provider_name(self) -> str:
        return self._name

    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        if self._fail:
            raise SourceClientError(self._name, "Simulated provider outage")
        return [
            RawResult(provider=self._name, provider_id=item.provider_id, payload={})
            for item in self._items
        ]

    async def get_paper(self, provider_id: str) -> RawResult | None:
        return None

    def normalize(self, raw: RawResult) -> NormalizedSource:
        for item in self._items:
            if item.provider_id == raw.provider_id:
                return item
        raise ValueError("Unexpected ID")

    async def search_normalized(
        self, query: str, filters: SearchFilters | None = None
    ) -> list[NormalizedSource]:
        if self._fail:
            raise SourceClientError(self._name, "Simulated provider outage")
        return list(self._items)


def test_query_generator_skips_executed_queries() -> None:
    """Initial query generation skips already-executed (query, provider) pairs."""
    qgen = QueryGenerator()
    executed = {("small language models benchmark", "openalex")}
    planned = qgen.generate_initial_queries(_sample_plan(), executed_queries=executed)

    pairs = {(q.query_text.lower(), q.provider) for q in planned}
    assert ("small language models benchmark", "openalex") not in pairs
    assert ("small language models benchmark", "arxiv") in pairs
    assert ("local llm vram quantization", "openalex") in pairs


async def test_query_generator_gap_queries_with_mock_llm() -> None:
    """Gap query generation uses LLMClient and filters out already-executed queries."""
    settings = Settings(_env_file=None, environment="test", gemini_api_key="test-key")
    resp = SimpleNamespace(
        text=json.dumps(
            {
                "queries": [
                    "small language models benchmark",  # already executed -> filtered
                    "edge SLM energy efficiency watts",
                ]
            }
        ),
        usage_metadata=SimpleNamespace(
            prompt_token_count=10, candidates_token_count=10, total_token_count=20
        ),
    )

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            return resp

    llm = LLMClient(settings, client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())))
    qgen = QueryGenerator(llm)

    planned, usage = await qgen.generate_gap_queries(
        main_question="Are SLMs suitable for local AI?",
        gap_descriptions=["Missing energy efficiency benchmarks"],
        providers=["openalex", "arxiv"],
        executed_queries={("small language models benchmark", "openalex")},
    )
    assert usage is not None and usage.total_tokens == 20
    assert ("edge SLM energy efficiency watts", "openalex") in {
        (q.query_text, q.provider) for q in planned
    }
    assert ("small language models benchmark", "openalex") not in {
        (q.query_text, q.provider) for q in planned
    }


async def test_search_executor_isolates_provider_failures() -> None:
    """One failing provider does not crash SearchExecutor; healthy providers succeed."""
    good_source = NormalizedSource(
        provider="openalex",
        provider_id="W1",
        title="SLM Benchmark Study",
        abstract="We evaluate small language models for local AI inference.",
        authors=[AuthorInfo(name="Jane Doe")],
        publication_year=2025,
        doi="10.1000/slm1",
        citation_count=25,
        has_abstract=True,
        has_doi=True,
        metadata_completeness=0.86,
        provider_ids={"openalex": "W1"},
    )
    executor = SearchExecutor(
        clients={
            "openalex": _StubSourceClient("openalex", [good_source]),
            "arxiv": _StubSourceClient("arxiv", fail=True),
        }
    )
    queries = [
        PlannedSearchQuery(query_text="slm benchmark", provider="openalex", subquestion_index=0),
        PlannedSearchQuery(query_text="slm benchmark", provider="arxiv", subquestion_index=0),
        PlannedSearchQuery(query_text="slm benchmark", provider="crossref", subquestion_index=0),
    ]
    sources, telemetry = await executor.execute(queries)

    assert len(sources) == 1
    assert sources[0].provider_id == "W1"
    statuses = {t.provider: t.status for t in telemetry}
    assert statuses == {"openalex": "completed", "arxiv": "failed", "crossref": "failed"}


def test_rank_sources_weights_and_abstract_penalty() -> None:
    """SCORE_WEIGHTS sum to 1.0 and rank_sources orders relevant abstract-bearing papers higher."""
    assert round(sum(SCORE_WEIGHTS.values()), 6) == 1.0

    with_abstract = NormalizedSource(
        provider="openalex",
        provider_id="W1",
        title="Small Language Models for Local AI Inference",
        abstract="Local AI inference with small language models reduces latency and VRAM.",
        publication_year=2025,
        citation_count=100,
        has_abstract=True,
        metadata_completeness=1.0,
        provider_ids={"openalex": "W1"},
    )
    without_abstract = NormalizedSource(
        provider="crossref",
        provider_id="10.1000/noabs",
        title="Unrelated Biology Paper",
        abstract=None,
        publication_year=2018,
        citation_count=0,
        has_abstract=False,
        metadata_completeness=0.4,
        provider_ids={"crossref": "10.1000/noabs"},
    )

    ranked = rank_sources(
        [without_abstract, with_abstract],
        main_question="Are small language models suitable for local AI inference?",
        subquestions=["How do SLMs perform on latency and VRAM?"],
        current_year=2026,
    )
    assert ranked[0].source.provider_id == "W1"
    assert ranked[0].relevance_score > ranked[1].relevance_score
    assert ranked[1].relevance_factors["abstract_penalty_applied"] == 1.0


async def test_source_repository_persists_queries_and_ranked_sources(
    db_session: AsyncSession,
) -> None:
    """SourceRepository persists SearchQuery, Source, and SourceProviderRecord rows."""
    session_repo = ResearchSessionRepository(db_session)
    session = await session_repo.create(question="Are SLMs suitable for local AI inference?")

    src = NormalizedSource(
        provider="openalex",
        provider_id="W1",
        title="Local SLM Study",
        abstract="Local inference benchmark.",
        authors=[AuthorInfo(name="Jane Doe")],
        publication_year=2025,
        doi="10.1000/local-slm",
        has_abstract=True,
        has_doi=True,
        metadata_completeness=0.86,
        provider_ids={"openalex": "W1", "arxiv": "2501.0001"},
        raw_metadata={"id": "W1"},
    )
    deduped = deduplicate_sources([src])
    ranked = rank_sources(deduped, main_question="Are SLMs suitable for local AI inference?")

    qgen = QueryGenerator()
    queries = qgen.generate_initial_queries(_sample_plan())[:2]
    exec_results = [
        SimpleNamespace(
            query_text=q.query_text,
            provider=q.provider,
            subquestion_index=q.subquestion_index,
            status="completed",
            results_count=1,
            duration_ms=42,
            executed_at=session.created_at,
            error_message=None,
        )
        for q in queries
    ]

    src_repo = SourceRepository(db_session)
    saved_queries = await src_repo.save_queries(session.id, exec_results)  # type: ignore[arg-type]
    # Calling save_queries again with same queries skips duplicates cleanly
    saved_again = await src_repo.save_queries(session.id, exec_results)  # type: ignore[arg-type]
    saved_sources = await src_repo.save_ranked_sources(session.id, ranked)
    loaded = await src_repo.list_sources_for_session(session.id)

    assert len(saved_queries) == 2
    assert len(saved_again) == 0
    assert len(saved_sources) == 1
    assert len(loaded) == 1
    assert loaded[0].doi == "10.1000/local-slm"
