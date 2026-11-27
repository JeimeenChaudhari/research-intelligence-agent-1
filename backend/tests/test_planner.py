"""Mocked unit and DB persistence tests for the Phase 5 Research Planner."""

import json
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.repositories.research_plan import ResearchPlanRepository
from app.repositories.research_session import ResearchSessionRepository
from app.research.nodes.planner import ResearchPlanner, build_planner_prompt
from app.schemas.planner import ResearchPlanOutput
from app.services.llm import LLMClient


def _planner_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        gemini_api_key="test-gemini-key",
        gemini_model="gemini-2.0-flash",
        gemini_max_retries=1,
    )


def _fake_llm_client(payload: dict[str, Any]) -> LLMClient:
    response = SimpleNamespace(
        text=json.dumps(payload),
        usage_metadata=SimpleNamespace(
            prompt_token_count=40,
            candidates_token_count=60,
            total_token_count=100,
        ),
    )

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            return response

    fake_genai = SimpleNamespace(aio=SimpleNamespace(models=_FakeModels()))
    return LLMClient(_planner_settings(), client=fake_genai)


def _sample_plan_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "main_question": "Are SLMs more suitable than LLMs for local AI applications?",
        "research_objectives": [
            "Compare task performance between SLMs and LLMs",
            "Evaluate local hardware and latency tradeoffs",
        ],
        "scope": "Locally deployable open-weight language models (2022-2026).",
        "subquestions": [
            {
                "question_text": "How do SLMs compare with LLMs on standard NLP benchmarks?",
                "rationale": "Quantifies capability gap.",
                "expected_evidence_type": "benchmark",
                "initial_queries": ["small language models vs LLM benchmark"],
            },
            {
                "question_text": "What hardware and VRAM are required for local inference?",
                "rationale": "Determines deployment feasibility.",
                "expected_evidence_type": "empirical",
                "initial_queries": ["local LLM VRAM quantization requirements"],
            },
        ],
        "comparison_dimensions": ["performance", "latency", "cost", "hardware", "privacy"],
        "search_keywords": ["small language models", "local inference", "quantization"],
        "required_evidence": ["benchmark accuracy", "tokens per second", "VRAM usage"],
        "suggested_sources": ["openalex", "semantic_scholar", "arxiv"],
        "date_relevance": "2022-2026",
        "research_strategy": "Search benchmark comparisons first, then edge deployment studies.",
        "potential_gaps": ["Limited standardized energy measurements across consumer GPUs"],
        "is_ambiguous": False,
        "ambiguity_notes": None,
        "clarification_questions": [],
    }
    base.update(overrides)
    return base


async def test_planner_comparison_question() -> None:
    """Planner generates a validated comparison plan with dimensions and subquestions."""
    planner = ResearchPlanner(_fake_llm_client(_sample_plan_payload()))
    plan, usage = await planner.plan(
        question="Are SLMs more suitable than LLMs for local AI applications?"
    )

    assert len(plan.subquestions) == 2
    assert "latency" in plan.comparison_dimensions
    assert plan.is_ambiguous is False
    assert usage.total_tokens == 100


async def test_planner_narrow_question_with_date_range() -> None:
    """Prompt includes date range and planner validates narrow-scope plan."""
    prompt = build_planner_prompt(
        question="What metrics assess temporal reasoning in LLMs?",
        date_from=date(2023, 1, 1),
        date_to=date(2025, 12, 31),
    )
    assert "2023-01-01 to 2025-12-31" in prompt

    payload = _sample_plan_payload(
        main_question="What metrics assess temporal reasoning in LLMs?",
        comparison_dimensions=[],
    )
    planner = ResearchPlanner(_fake_llm_client(payload))
    plan, _ = await planner.plan(
        question="What metrics assess temporal reasoning in LLMs?",
        date_from=date(2023, 1, 1),
    )
    assert plan.main_question == "What metrics assess temporal reasoning in LLMs?"


async def test_planner_ambiguous_question_flags_clarifications() -> None:
    """Ambiguous questions populate is_ambiguous and clarification_questions."""
    payload = _sample_plan_payload(
        main_question="Is AI getting better?",
        is_ambiguous=True,
        ambiguity_notes="'Better' is undefined across domains and metrics.",
        clarification_questions=[
            "Which AI domain are you focusing on (NLP, vision, coding)?",
            "Are you measuring accuracy, safety, or cost efficiency?",
        ],
    )
    planner = ResearchPlanner(_fake_llm_client(payload))
    plan, _ = await planner.plan(question="Is AI getting better?")

    assert plan.is_ambiguous is True
    assert len(plan.clarification_questions) == 2


async def test_planner_multipart_question() -> None:
    """Multi-part questions produce distinct subquestions covering each part."""
    payload = _sample_plan_payload(
        main_question="How does LoRA reduce memory and how does it affect accuracy?",
        subquestions=[
            {
                "question_text": "How much GPU memory does LoRA save compared to full fine-tuning?",
                "rationale": "Addresses the memory part.",
                "expected_evidence_type": "empirical",
                "initial_queries": ["LoRA memory footprint fine-tuning"],
            },
            {
                "question_text": (
                    "How does LoRA downstream task accuracy compare to full fine-tuning?"
                ),
                "rationale": "Addresses the accuracy part.",
                "expected_evidence_type": "benchmark",
                "initial_queries": ["LoRA vs full fine-tuning accuracy"],
            },
        ],
    )
    planner = ResearchPlanner(_fake_llm_client(payload))
    plan, _ = await planner.plan(
        question="How does LoRA reduce memory and how does it affect accuracy?"
    )
    assert len(plan.subquestions) == 2


def test_duplicate_subquestions_rejected() -> None:
    """ResearchPlanOutput rejects duplicate subquestions (case-insensitive)."""
    dup_subq = {
        "question_text": "How do SLMs compare to LLMs in accuracy?",
        "rationale": "Test rationale",
        "expected_evidence_type": "benchmark",
        "initial_queries": ["slm vs llm"],
    }
    payload = _sample_plan_payload(subquestions=[dup_subq, dup_subq])
    with pytest.raises(ValidationError, match="Duplicate subquestion"):
        ResearchPlanOutput.model_validate(payload)


async def test_planner_rejects_too_short_question() -> None:
    """Questions shorter than 10 characters fail fast before calling LLM."""
    planner = ResearchPlanner(_fake_llm_client(_sample_plan_payload()))
    with pytest.raises(ValueError, match="at least 10 characters"):
        await planner.plan(question="short?")


async def test_research_plan_repository_persists_plan_and_subquestions(
    db_session: AsyncSession,
) -> None:
    """ResearchPlanRepository saves plan and ordered subquestions linked to session."""
    session_repo = ResearchSessionRepository(db_session)
    session = await session_repo.create(
        question="Are SLMs more suitable than LLMs for local AI applications?"
    )

    plan_output = ResearchPlanOutput.model_validate(_sample_plan_payload())
    plan_repo = ResearchPlanRepository(db_session)
    saved = await plan_repo.save_plan(session.id, plan_output)

    loaded = await plan_repo.get_by_session_id(session.id)
    assert loaded is not None
    assert loaded.id == saved.id
    assert len(loaded.subquestions) == 2
    ordered = sorted(loaded.subquestions, key=lambda s: s.order_index)
    assert ordered[0].order_index == 0
    assert ordered[1].order_index == 1
