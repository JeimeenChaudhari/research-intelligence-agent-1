"""Tests for Phase 8 deterministic coverage evaluation and gap analysis."""

import json
from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.evaluation.coverage import evaluate_coverage
from app.repositories.research_plan import ResearchPlanRepository
from app.repositories.research_session import ResearchSessionRepository
from app.research.nodes.gap_analyzer import GapAnalyzer
from app.schemas.evidence import ExtractedEvidence
from app.schemas.planner import ResearchPlanOutput
from app.services.llm import LLMClient


def _ev(
    source_key: str,
    subq_idx: int,
    *,
    relevant: bool = True,
    score: float = 0.85,
) -> ExtractedEvidence:
    return ExtractedEvidence(
        source_key=source_key,
        source_title=f"Paper {source_key}",
        subquestion_index=subq_idx,
        key_findings="SLMs reduce VRAM usage by 4x.",
        evidence_type="empirical",
        relevance_score=score,
        relevance_explanation="Directly relevant.",
        extraction_confidence="high",
        is_relevant=relevant,
    )


def test_coverage_evaluator_full_partial_and_uncovered() -> None:
    """evaluate_coverage computes deterministic heuristic scores across all states."""
    subqs = ["Q0: Benchmarks?", "Q1: Hardware?", "Q2: Privacy?"]

    # Full coverage: >= 2 relevant items each -> 1.0
    full = evaluate_coverage(
        subquestions=subqs,
        evidence_items=[
            _ev("s1", 0),
            _ev("s2", 0),
            _ev("s3", 1),
            _ev("s4", 1),
            _ev("s5", 2),
            _ev("s6", 2),
        ],
        coverage_threshold=0.70,
    )
    assert full.coverage_score == 1.0
    assert full.is_sufficient is True
    assert full.covered_count == 3

    # Mixed coverage: Q0 covered (1.0), Q1 partial (0.5), Q2 uncovered (0.0) -> 1.5 / 3 = 0.5
    mixed = evaluate_coverage(
        subquestions=subqs,
        evidence_items=[
            _ev("s1", 0),
            _ev("s2", 0),
            _ev("s3", 1),
            _ev("s4", 2, relevant=False, score=0.2),  # irrelevant -> ignored
        ],
        coverage_threshold=0.70,
    )
    assert mixed.coverage_score == 0.5
    assert mixed.is_sufficient is False
    assert mixed.covered_count == 1
    assert mixed.partial_count == 1
    assert mixed.uncovered_count == 1
    assert mixed.is_heuristic is True


async def test_gap_analyzer_skips_llm_when_covered_and_analyzes_when_incomplete() -> None:
    """GapAnalyzer returns [] without calling LLM when all subquestions are covered."""
    settings = Settings(_env_file=None, environment="test", gemini_api_key="test-key")
    calls = 0

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "gaps": [
                            {
                                "subquestion_index": 1,
                                "gap_description": "Missing local GPU VRAM benchmarks.",
                                "evidence_type_needed": "benchmark",
                                "suggested_query_directions": ["SLM VRAM RTX 4090 benchmark"],
                            }
                        ]
                    }
                ),
                usage_metadata=SimpleNamespace(
                    prompt_token_count=15, candidates_token_count=20, total_token_count=35
                ),
            )

    llm = LLMClient(settings, client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())))
    analyzer = GapAnalyzer(llm)

    subqs = ["Q0: Accuracy?", "Q1: VRAM?"]
    covered_eval = evaluate_coverage(
        subquestions=subqs,
        evidence_items=[_ev("s1", 0), _ev("s2", 0), _ev("s3", 1), _ev("s4", 1)],
    )
    gaps_none, usage_none = await analyzer.analyze(
        main_question="SLMs vs LLMs",
        evaluation=covered_eval,
        evidence_items=[],
    )
    assert gaps_none == []
    assert usage_none is None
    assert calls == 0

    incomplete_eval = evaluate_coverage(
        subquestions=subqs,
        evidence_items=[_ev("s1", 0), _ev("s2", 0)],
    )
    gaps, usage = await analyzer.analyze(
        main_question="SLMs vs LLMs",
        evaluation=incomplete_eval,
        evidence_items=[_ev("s1", 0)],
    )
    assert calls == 1
    assert usage is not None and usage.total_tokens == 35
    assert len(gaps) == 1
    assert gaps[0].subquestion_index == 1


async def test_update_subquestion_coverage_persists_to_db(db_session: AsyncSession) -> None:
    """ResearchPlanRepository.update_subquestion_coverage updates DB rows."""
    session_repo = ResearchSessionRepository(db_session)
    session = await session_repo.create(question="Are SLMs suitable for local AI?")

    plan_output = ResearchPlanOutput.model_validate(
        {
            "main_question": "Are SLMs suitable for local AI?",
            "research_objectives": ["Compare SLMs and LLMs"],
            "scope": "Open-weight local models (2022-2026)",
            "subquestions": [
                {
                    "question_text": "How do SLMs compare on benchmarks?",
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
            "research_strategy": "Search benchmarks.",
        }
    )
    plan_repo = ResearchPlanRepository(db_session)
    await plan_repo.save_plan(session.id, plan_output)

    eval_result = evaluate_coverage(
        subquestions=[s.question_text for s in plan_output.subquestions],
        evidence_items=[_ev("s1", 0), _ev("s2", 0), _ev("s3", 1)],
    )
    await plan_repo.update_subquestion_coverage(session.id, eval_result)

    loaded = await plan_repo.get_by_session_id(session.id)
    assert loaded is not None
    ordered = sorted(loaded.subquestions, key=lambda s: s.order_index)
    assert ordered[0].is_covered is True
    assert ordered[0].evidence_count == 2
    assert ordered[1].is_covered is False
    assert ordered[1].evidence_count == 1
