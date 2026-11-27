"""Tests for Phase 10 Evidence Synthesis, Contradiction Analysis, and Plan/Source APIs."""

import json
from types import SimpleNamespace
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.exceptions import LLMOutputError
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.research_plan import ResearchPlanRepository
from app.repositories.research_session import ResearchSessionRepository
from app.repositories.source_repository import SourceRepository
from app.repositories.synthesis_repository import SynthesisRepository
from app.research.nodes.contradiction_analyzer import ContradictionAnalyzer
from app.research.nodes.evidence_synthesizer import EvidenceSynthesizer
from app.schemas.evidence import ExtractedEvidence
from app.schemas.planner import ResearchPlanOutput
from app.schemas.retrieval import RankedSource
from app.services.llm import LLMClient
from app.sources.base import NormalizedSource


def _ev(key: str, findings: str, *, relevant: bool = True) -> ExtractedEvidence:
    return ExtractedEvidence(
        source_key=key,
        source_title=f"Paper {key}",
        subquestion_index=0,
        key_findings=findings,
        evidence_type="empirical",
        relevance_score=0.9,
        relevance_explanation="Relevant.",
        extraction_confidence="high",
        is_relevant=relevant,
    )


def _mock_llm(payloads: list[Any]) -> LLMClient:
    queue = list(payloads)
    settings = Settings(_env_file=None, environment="test", gemini_api_key="test-key")

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            item = queue.pop(0)
            return SimpleNamespace(
                text=json.dumps(item),
                usage_metadata=SimpleNamespace(
                    prompt_token_count=10, candidates_token_count=15, total_token_count=25
                ),
            )

    return LLMClient(settings, client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())))


async def test_synthesizer_valid_claims_and_insufficient_evidence() -> None:
    """Synthesizer produces grounded claims and skips LLM when no relevant evidence exists."""
    synthesizer_empty = EvidenceSynthesizer(_mock_llm([]))
    empty_out, empty_usage = await synthesizer_empty.synthesize(
        main_question="SLMs vs LLMs?",
        subquestions=["Q0"],
        evidence_items=[_ev("s1", "Irrelevant", relevant=False)],
    )
    assert empty_out.claims == []
    assert empty_usage is None
    assert empty_out.overall_limitations_note is not None

    syn_payload = {
        "claims": [
            {
                "claim_text": "Quantized 7B SLMs run comfortably within 6GB VRAM.",
                "claim_type": "consensus",
                "supporting_evidence_keys": ["openalex:W1", "openalex:W2"],
                "confidence": "supported",
                "uncertainty_note": None,
                "subquestion_index": 0,
            }
        ],
        "consensus_findings": ["4-bit quantization reduces VRAM by ~50-75%."],
        "overall_limitations_note": "Abstract-only evidence.",
    }
    synthesizer = EvidenceSynthesizer(_mock_llm([syn_payload]))
    out, usage = await synthesizer.synthesize(
        main_question="SLMs vs LLMs?",
        subquestions=["What VRAM do SLMs need?"],
        evidence_items=[
            _ev("openalex:W1", "4-bit 7B uses 4.5GB VRAM."),
            _ev("openalex:W2", "Quantized 7B fits on 6GB GPUs."),
        ],
    )
    assert usage is not None and usage.total_tokens == 25
    assert len(out.claims) == 1
    assert out.claims[0].supporting_evidence_keys == ["openalex:W1", "openalex:W2"]


async def test_synthesizer_rejects_hallucinated_evidence_ids() -> None:
    """Claims citing only non-existent evidence keys raise LLMOutputError."""
    bad_payload = {
        "claims": [
            {
                "claim_text": "Hallucinated claim with fabricated source.",
                "claim_type": "synthesis",
                "supporting_evidence_keys": ["fake:W999"],
                "confidence": "supported",
            }
        ],
        "consensus_findings": [],
    }
    synthesizer = EvidenceSynthesizer(_mock_llm([bad_payload]))
    with pytest.raises(LLMOutputError, match="unknown evidence keys"):
        await synthesizer.synthesize(
            main_question="SLMs vs LLMs?",
            subquestions=["Q0"],
            evidence_items=[_ev("openalex:W1", "Real finding.")],
        )


async def test_contradiction_analyzer_deduplicates_and_filters() -> None:
    """ContradictionAnalyzer deduplicates swapped pairs and ignores self/unknown keys."""
    payload = {
        "contradictions": [
            {
                "evidence_a_key": "openalex:W2",
                "evidence_b_key": "openalex:W1",
                "contradiction_type": "methodological",
                "aspect": "Energy efficiency",
                "description": "W1 reports higher efficiency than W2.",
                "explanation": "W1 measured batch=1 while W2 measured batch=32.",
            },
            {
                "evidence_a_key": "openalex:W1",
                "evidence_b_key": "openalex:W2",
                "contradiction_type": "methodological",
                "aspect": "Energy efficiency duplicate",
                "description": "Duplicate swapped pair.",
                "explanation": "Should be deduplicated.",
            },
            {
                "evidence_a_key": "openalex:W1",
                "evidence_b_key": "openalex:W1",
                "contradiction_type": "direct",
                "aspect": "Self",
                "description": "Invalid self contradiction.",
                "explanation": "Should be ignored.",
            },
        ]
    }
    analyzer = ContradictionAnalyzer(_mock_llm([payload]))
    contradictions, usage = await analyzer.analyze(
        main_question="Are SLMs more energy efficient?",
        evidence_items=[
            _ev("openalex:W1", "SLMs use less energy at batch=1."),
            _ev("openalex:W2", "LLMs amortize energy better at batch=32."),
        ],
    )
    assert usage is not None
    assert len(contradictions) == 1
    assert contradictions[0].evidence_a_key == "openalex:W1"
    assert contradictions[0].evidence_b_key == "openalex:W2"


async def test_synthesis_repository_and_plan_source_endpoints(
    db_session: AsyncSession,
    db_client: AsyncClient,
) -> None:
    """SynthesisRepository persists claims/contradictions and /plan & /sources endpoints work."""
    session = await ResearchSessionRepository(db_session).create(
        question="Are SLMs suitable for local AI?"
    )
    plan_output = ResearchPlanOutput.model_validate(
        {
            "main_question": "Are SLMs suitable for local AI?",
            "research_objectives": ["Evaluate SLMs"],
            "scope": "Open-weight local models (2022-2026)",
            "subquestions": [
                {
                    "question_text": "How do SLMs compare on benchmarks?",
                    "rationale": "Accuracy.",
                    "expected_evidence_type": "benchmark",
                    "initial_queries": ["SLM benchmark"],
                },
                {
                    "question_text": "What hardware do SLMs require?",
                    "rationale": "Hardware.",
                    "expected_evidence_type": "empirical",
                    "initial_queries": ["SLM hardware"],
                },
            ],
            "comparison_dimensions": ["accuracy"],
            "search_keywords": ["SLM"],
            "required_evidence": ["benchmark"],
            "suggested_sources": ["openalex"],
            "date_relevance": "2022-2026",
            "research_strategy": "Search benchmarks.",
        }
    )
    await ResearchPlanRepository(db_session).save_plan(session.id, plan_output)

    ranked = [
        RankedSource(
            source=NormalizedSource(
                provider="openalex",
                provider_id="W1",
                title="SLM Paper 1",
                abstract="Abstract 1",
                has_abstract=True,
                metadata_completeness=0.8,
                provider_ids={"openalex": "W1"},
            ),
            relevance_score=0.9,
            relevance_factors={"query_match": 0.9},
        ),
        RankedSource(
            source=NormalizedSource(
                provider="openalex",
                provider_id="W2",
                title="SLM Paper 2",
                abstract="Abstract 2",
                has_abstract=True,
                metadata_completeness=0.8,
                provider_ids={"openalex": "W2"},
            ),
            relevance_score=0.85,
            relevance_factors={"query_match": 0.85},
        ),
    ]
    saved_sources = await SourceRepository(db_session).save_ranked_sources(session.id, ranked)
    source_id_map = {"openalex:W1": saved_sources[0].id, "openalex:W2": saved_sources[1].id}

    ev_items = [_ev("openalex:W1", "Finding 1"), _ev("openalex:W2", "Finding 2")]
    saved_ev = await EvidenceRepository(db_session).save_evidence_items(
        session_id=session.id,
        items=ev_items,
        source_id_map=source_id_map,
    )
    ev_id_map = {"openalex:W1": saved_ev[0].id, "openalex:W2": saved_ev[1].id}

    syn_out, _ = await EvidenceSynthesizer(
        _mock_llm(
            [
                {
                    "claims": [
                        {
                            "claim_text": "SLMs are viable for local deployment.",
                            "claim_type": "consensus",
                            "supporting_evidence_keys": ["openalex:W1"],
                            "confidence": "supported",
                        }
                    ],
                    "consensus_findings": ["Viable locally."],
                }
            ]
        )
    ).synthesize(main_question=session.question, subquestions=["Q0"], evidence_items=ev_items)

    contradictions, _ = await ContradictionAnalyzer(
        _mock_llm(
            [
                {
                    "contradictions": [
                        {
                            "evidence_a_key": "openalex:W2",
                            "evidence_b_key": "openalex:W1",
                            "contradiction_type": "partial",
                            "aspect": "Latency",
                            "description": "Different latency reported.",
                            "explanation": "Different GPU hardware.",
                        }
                    ]
                }
            ]
        )
    ).analyze(main_question=session.question, evidence_items=ev_items)

    syn_repo = SynthesisRepository(db_session)
    saved_claims = await syn_repo.save_claims(
        session_id=session.id,
        claims=syn_out.claims,
        evidence_id_map=ev_id_map,
    )
    saved_contradictions = await syn_repo.save_contradictions(
        session_id=session.id,
        contradictions=contradictions,
        evidence_id_map=ev_id_map,
        source_id_map=source_id_map,
    )
    assert len(saved_claims) == 1
    assert len(saved_contradictions) == 1
    assert saved_contradictions[0].evidence_a_id < saved_contradictions[0].evidence_b_id

    # Verify /plan, /sources, and /sources/{id} API endpoints
    plan_resp = await db_client.get(f"/api/v1/research/{session.id}/plan")
    assert plan_resp.status_code == 200
    assert len(plan_resp.json()["subquestions"]) == 2

    sources_resp = await db_client.get(f"/api/v1/research/{session.id}/sources")
    assert sources_resp.status_code == 200
    assert sources_resp.json()["total"] == 2

    detail_resp = await db_client.get(
        f"/api/v1/research/{session.id}/sources/{saved_sources[0].id}"
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["abstract"] == "Abstract 1"
