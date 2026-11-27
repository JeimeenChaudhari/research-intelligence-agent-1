"""Tests for Phase 9 LangGraph StateGraph, routing, workflow runner, and progress/cancel APIs."""

import json
import time
from types import SimpleNamespace
from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.repositories.research_session import ResearchSessionRepository
from app.research.graph import ResearchGraphDeps, build_research_graph
from app.research.nodes.evidence_extractor import EvidenceExtractor
from app.research.nodes.gap_analyzer import GapAnalyzer
from app.research.nodes.planner import ResearchPlanner
from app.research.nodes.query_generator import QueryGenerator
from app.research.nodes.search_executor import SearchExecutor
from app.research.routing import evaluate_stop_reason, route_research_decision
from app.research.state import ResearchState
from app.research.workflow import run_research_workflow
from app.services.llm import LLMClient
from app.sources.base import BaseSourceClient, NormalizedSource, RawResult, SearchFilters


def _settings(**overrides: Any) -> Settings:
    defaults: dict[str, Any] = {
        "_env_file": None,
        "environment": "test",
        "gemini_api_key": "test-key",
        "max_research_iterations": 3,
        "max_sources_per_session": 50,
        "coverage_threshold_standard": 0.70,
        "research_timeout_seconds": 600,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _mock_llm_from_queue(payloads: list[Any]) -> LLMClient:
    queue = list(payloads)

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return SimpleNamespace(
                text=json.dumps(item),
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10,
                    candidates_token_count=10,
                    total_token_count=20,
                ),
            )

    return LLMClient(_settings(), client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())))


class _FakeSourceClient(BaseSourceClient):
    def __init__(self, name: str, pages_by_call: list[list[NormalizedSource]]) -> None:
        self._name = name
        self._pages = list(pages_by_call)

    @property
    def provider_name(self) -> str:
        return self._name

    async def search(self, query: str, filters: SearchFilters | None = None) -> list[RawResult]:
        return []

    async def get_paper(self, provider_id: str) -> RawResult | None:
        return None

    def normalize(self, raw: RawResult) -> NormalizedSource:
        raise NotImplementedError

    async def search_normalized(
        self, query: str, filters: SearchFilters | None = None
    ) -> list[NormalizedSource]:
        if not self._pages:
            return []
        return self._pages.pop(0)


def _plan_payload() -> dict[str, Any]:
    return {
        "main_question": "Are SLMs suitable for local AI inference?",
        "research_objectives": ["Compare SLMs vs LLMs"],
        "scope": "Open-weight local models (2022-2026)",
        "subquestions": [
            {
                "question_text": "How do SLMs perform on reasoning benchmarks?",
                "rationale": "Capability comparison.",
                "expected_evidence_type": "benchmark",
                "initial_queries": ["SLM benchmark"],
            },
            {
                "question_text": "What VRAM do local SLMs require?",
                "rationale": "Hardware requirements.",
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
    }


def _evidence_payload(findings: str) -> dict[str, Any]:
    return {
        "research_objective": "Evaluate SLMs",
        "methodology": "Empirical benchmark",
        "dataset_or_setting": "MMLU",
        "key_findings": findings,
        "limitations": None,
        "supporting_passage": findings,
        "evidence_type": "benchmark",
        "relevance_score": 0.9,
        "relevance_explanation": "Directly relevant.",
        "extraction_confidence": "high",
        "is_relevant": True,
    }


def _source(pid: str, title: str, abstract: str) -> NormalizedSource:
    return NormalizedSource(
        provider="openalex",
        provider_id=pid,
        title=title,
        abstract=abstract,
        publication_year=2025,
        has_abstract=True,
        metadata_completeness=0.85,
        provider_ids={"openalex": pid},
    )


def test_routing_stopping_conditions() -> None:
    """All deterministic stopping conditions route cleanly without LLM calls."""
    assert evaluate_stop_reason({"is_cancelled": True}) == "user_cancelled"
    assert (
        evaluate_stop_reason({"started_at_monotonic": time.monotonic() - 10, "timeout_seconds": 5})
        == "timeout_reached"
    )
    assert evaluate_stop_reason({"iteration_count": 3, "max_iterations": 3}) == (
        "max_iterations_reached"
    )
    assert (
        evaluate_stop_reason({"deduplicated_sources": [1, 2], "max_sources": 2})  # type: ignore[list-item]
        == "max_sources_reached"
    )
    assert evaluate_stop_reason({"consecutive_empty_iterations": 2}) == "search_saturation"

    assert route_research_decision({"is_cancelled": True}) == "completion_handler"
    assert route_research_decision({"iteration_count": 3, "max_iterations": 3}) == "synthesize"
    assert route_research_decision({"coverage_score": 0.75, "coverage_threshold": 0.70}) == (
        "synthesize"
    )
    assert route_research_decision({"coverage_score": 0.30, "coverage_threshold": 0.70}) == (
        "gap_analyzer"
    )


async def test_graph_completes_on_first_pass_when_covered() -> None:
    """Graph skips gap_analyzer when first iteration meets coverage threshold."""
    s1 = _source("W1", "SLM Reasoning Benchmark", "Reasoning benchmark results for SLMs.")
    s2 = _source("W2", "SLM Reasoning MMLU", "MMLU reasoning benchmark comparison.")
    s3 = _source("W3", "Local SLM VRAM Usage", "VRAM hardware requirements for local SLMs.")
    s4 = _source("W4", "Local SLM VRAM Quantized", "Quantized VRAM hardware usage.")

    llm = _mock_llm_from_queue(
        [
            _plan_payload(),
            _evidence_payload("SLMs reach 78% MMLU."),
            _evidence_payload("SLMs reach 80% GSM8K."),
            _evidence_payload("4-bit 7B SLM uses 4GB VRAM."),
            _evidence_payload("8-bit 7B SLM uses 8GB VRAM."),
        ]
    )
    client = _FakeSourceClient("openalex", [[s1, s2], [s3, s4]])
    deps = ResearchGraphDeps(
        planner=ResearchPlanner(llm),
        query_generator=QueryGenerator(llm),
        search_executor=SearchExecutor({"openalex": client}),
        evidence_extractor=EvidenceExtractor(llm, concurrency=1),
        gap_analyzer=GapAnalyzer(llm),
        source_clients={"openalex": client},
    )
    graph = build_research_graph(deps)
    result: ResearchState = await graph.ainvoke(
        {
            "session_id": "s1",
            "question": "Are SLMs suitable for local AI inference?",
            "depth": "standard",
            "iteration_count": 0,
            "max_iterations": 3,
            "max_sources": 50,
            "coverage_threshold": 0.70,
            "consecutive_empty_iterations": 0,
            "started_at_monotonic": time.monotonic(),
            "timeout_seconds": 600,
            "is_cancelled": False,
        }
    )

    assert result["iteration_count"] == 1
    assert result["coverage_score"] == 1.0
    assert result["synthesis_completed"] is True
    assert "gap_analyzer" not in result["nodes_completed"]


async def test_graph_iterates_on_gaps_then_completes() -> None:
    """Insufficient coverage triggers gap_analyzer -> query_generator -> iteration 2."""
    s1 = _source("W1", "SLM Reasoning Benchmark", "Reasoning benchmark results for SLMs.")
    s2 = _source("W2", "SLM Reasoning MMLU", "MMLU reasoning benchmark comparison.")
    s3 = _source("W3", "Local SLM VRAM Usage", "VRAM hardware requirements for local SLMs.")
    s4 = _source("W4", "Local SLM VRAM Quantized", "Quantized VRAM hardware usage.")

    llm = _mock_llm_from_queue(
        [
            _plan_payload(),
            # Iter 1: only subq 0 sources found -> coverage = 0.5 < 0.70
            _evidence_payload("SLMs reach 78% MMLU."),
            _evidence_payload("SLMs reach 80% GSM8K."),
            # Gap analyzer + gap query generator
            {
                "gaps": [
                    {
                        "subquestion_index": 1,
                        "gap_description": "Missing VRAM hardware benchmarks.",
                        "evidence_type_needed": "empirical",
                        "suggested_query_directions": ["local SLM VRAM 4-bit"],
                    }
                ]
            },
            {"queries": ["local SLM VRAM 4-bit"]},
            # Iter 2: subq 1 sources found -> coverage = 1.0 >= 0.70
            _evidence_payload("4-bit 7B SLM uses 4GB VRAM."),
            _evidence_payload("8-bit 7B SLM uses 8GB VRAM."),
        ]
    )
    client = _FakeSourceClient("openalex", [[s1, s2], [], [s3, s4]])
    deps = ResearchGraphDeps(
        planner=ResearchPlanner(llm),
        query_generator=QueryGenerator(llm),
        search_executor=SearchExecutor({"openalex": client}),
        evidence_extractor=EvidenceExtractor(llm, concurrency=1),
        gap_analyzer=GapAnalyzer(llm),
        source_clients={"openalex": client},
    )
    graph = build_research_graph(deps)
    result: ResearchState = await graph.ainvoke(
        {
            "session_id": "s2",
            "question": "Are SLMs suitable for local AI inference?",
            "depth": "standard",
            "iteration_count": 0,
            "max_iterations": 3,
            "max_sources": 50,
            "coverage_threshold": 0.70,
            "consecutive_empty_iterations": 0,
            "started_at_monotonic": time.monotonic(),
            "timeout_seconds": 600,
            "is_cancelled": False,
        }
    )

    assert result["iteration_count"] == 2
    assert result["coverage_score"] == 1.0
    assert "gap_analyzer" in result["nodes_completed"]
    assert result["synthesis_completed"] is True


async def test_graph_handles_planner_failure_gracefully() -> None:
    """Planner failure routes directly to completion_handler with stop_reason='planner_failed'."""
    llm = _mock_llm_from_queue([RuntimeError("planner down"), RuntimeError("retry down")])
    client = _FakeSourceClient("openalex", [])
    deps = ResearchGraphDeps(
        planner=ResearchPlanner(llm),
        query_generator=QueryGenerator(llm),
        search_executor=SearchExecutor({"openalex": client}),
        evidence_extractor=EvidenceExtractor(llm),
        gap_analyzer=GapAnalyzer(llm),
        source_clients={"openalex": client},
    )
    graph = build_research_graph(deps)
    result: ResearchState = await graph.ainvoke(
        {"session_id": "s-fail", "question": "Are SLMs suitable for local AI?"}
    )
    assert result["stop_reason"] == "planner_failed"
    assert result["nodes_completed"] == ["research_planner", "completion_handler"]


async def test_workflow_runner_and_progress_cancel_endpoints(
    db_engine: AsyncEngine,
    db_client: AsyncClient,
) -> None:
    """run_research_workflow persists progress/logs and progress/cancel endpoints work."""
    factory = async_sessionmaker(bind=db_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        repo = ResearchSessionRepository(db)
        session = await repo.create(question="Are SLMs suitable for local AI inference?")
        session_id = session.id

    s1 = _source("W1", "SLM Reasoning Benchmark", "Reasoning benchmark results for SLMs.")
    s2 = _source("W2", "SLM Reasoning MMLU", "MMLU reasoning benchmark comparison.")
    s3 = _source("W3", "Local SLM VRAM Usage", "VRAM hardware requirements for local SLMs.")
    s4 = _source("W4", "Local SLM VRAM Quantized", "Quantized VRAM hardware usage.")

    llm = _mock_llm_from_queue(
        [
            _plan_payload(),
            _evidence_payload("SLMs reach 78% MMLU."),
            _evidence_payload("SLMs reach 80% GSM8K."),
            _evidence_payload("4-bit 7B SLM uses 4GB VRAM."),
            _evidence_payload("8-bit 7B SLM uses 8GB VRAM."),
        ]
    )
    client = _FakeSourceClient("openalex", [[s1, s2], [s3, s4]])
    deps = ResearchGraphDeps(
        planner=ResearchPlanner(llm),
        query_generator=QueryGenerator(llm),
        search_executor=SearchExecutor({"openalex": client}),
        evidence_extractor=EvidenceExtractor(llm, concurrency=1),
        gap_analyzer=GapAnalyzer(llm),
        source_clients={"openalex": client},
    )

    await run_research_workflow(
        session_id=session_id,
        settings=_settings(),
        session_factory=factory,
        deps=deps,
    )

    prog_resp = await db_client.get(f"/api/v1/research/{session_id}/progress")
    assert prog_resp.status_code == 200
    prog = prog_resp.json()
    assert prog["status"] == "completed"
    assert prog["coverage_score"] == 1.0
    assert "research_planner" in prog["nodes_completed"]
    assert "completion_handler" in prog["nodes_completed"]

    # Already completed -> POST /cancel returns 409 Conflict
    cancel_completed = await db_client.post(f"/api/v1/research/{session_id}/cancel")
    assert cancel_completed.status_code == 409

    # Pending session -> POST /cancel returns 202 Accepted
    create_resp = await db_client.post(
        "/api/v1/research",
        json={"question": "Pending session to test cooperative cancellation"},
    )
    pending_id = create_resp.json()["session_id"]
    cancel_pending = await db_client.post(f"/api/v1/research/{pending_id}/cancel")
    assert cancel_pending.status_code == 202
    assert cancel_pending.json()["status"] == "cancellation_requested"
