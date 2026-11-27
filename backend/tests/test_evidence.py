"""Mocked unit and DB persistence tests for Phase 7 Evidence Extraction."""

import json
from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.research_session import ResearchSessionRepository
from app.repositories.source_repository import SourceRepository
from app.research.nodes.evidence_extractor import (
    EvidenceExtractor,
    build_extraction_prompt,
)
from app.schemas.retrieval import RankedSource
from app.services.llm import LLMClient
from app.sources.base import NormalizedSource


def _make_ranked(
    provider_id: str,
    *,
    title: str = "SLM Edge Benchmark",
    abstract: str | None = "We evaluate 7B models on MMLU.",
    relevance_score: float = 0.85,
    subq_idx: int | None = 0,
) -> RankedSource:
    return RankedSource(
        source=NormalizedSource(
            provider="openalex",
            provider_id=provider_id,
            title=title,
            abstract=abstract,
            publication_year=2025,
            has_abstract=abstract is not None,
            metadata_completeness=0.8,
            provider_ids={"openalex": provider_id},
        ),
        relevance_score=relevance_score,
        relevance_factors={"query_match": 0.9},
        best_subquestion_index=subq_idx,
    )


def _fake_llm(responses: list[Any]) -> LLMClient:
    queue = list(responses)
    settings = Settings(_env_file=None, environment="test", gemini_api_key="test-key")

    class _FakeModels:
        async def generate_content(self, **_kwargs: Any) -> Any:
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return SimpleNamespace(
                text=json.dumps(item),
                usage_metadata=SimpleNamespace(
                    prompt_token_count=20,
                    candidates_token_count=30,
                    total_token_count=50,
                ),
            )

    return LLMClient(settings, client=SimpleNamespace(aio=SimpleNamespace(models=_FakeModels())))


def test_build_extraction_prompt_truncates_long_abstract() -> None:
    """Abstracts longer than 2000 chars are truncated before sending to Gemini."""
    long_abstract = "A" * 3500
    prompt = build_extraction_prompt(
        title="Test",
        abstract=long_abstract,
        year=2025,
        venue="NeurIPS",
        main_question="Main Q",
        subquestion="Sub Q",
    )
    assert "A" * 2000 in prompt
    assert "A" * 2001 not in prompt


async def test_extract_relevant_and_irrelevant_and_missing_abstract() -> None:
    """Relevant abstracts extract evidence, irrelevant flag low score, missing are skipped."""
    relevant_payload = {
        "research_objective": "Compare 7B SLM vs GPT-4 on MMLU",
        "methodology": None,
        "dataset_or_setting": "MMLU",
        "key_findings": "7B SLM achieves 78% of LLM accuracy with 8x less VRAM.",
        "limitations": None,
        "supporting_passage": "Our 7B model reached 72.3% on MMLU.",
        "evidence_type": "benchmark",
        "relevance_score": 0.9,
        "relevance_explanation": "Directly benchmarks SLM vs LLM.",
        "extraction_confidence": "high",
        "is_relevant": True,
    }
    irrelevant_payload = {
        "research_objective": "Study protein folding",
        "methodology": None,
        "dataset_or_setting": None,
        "key_findings": "Protein folding speed improved.",
        "limitations": None,
        "supporting_passage": None,
        "evidence_type": "empirical",
        "relevance_score": 0.1,
        "relevance_explanation": "Unrelated to language models.",
        "extraction_confidence": "high",
        "is_relevant": False,
    }

    extractor = EvidenceExtractor(_fake_llm([relevant_payload, irrelevant_payload]))
    batch = await extractor.extract_batch(
        [
            _make_ranked("W1", abstract="Our 7B model reached 72.3% on MMLU."),
            _make_ranked("W2", title="Protein Folding", abstract="We fold proteins."),
            _make_ranked("W3", title="No Abstract Paper", abstract=None),
        ],
        main_question="Are SLMs suitable for local AI?",
        subquestions=["How do SLMs compare on benchmarks?"],
    )

    assert batch.skipped_no_abstract == 1
    assert len(batch.failed_source_keys) == 0
    assert len(batch.evidence_items) == 2
    assert batch.total_tokens == 100

    first = batch.evidence_items[0]
    assert first.has_missing_fields is True
    assert set(first.missing_fields) == {"methodology", "limitations"}
    assert batch.evidence_items[1].is_relevant is False


async def test_extract_isolates_single_source_failure() -> None:
    """A failure on one source does not crash extraction for remaining sources."""
    good_payload = {
        "research_objective": None,
        "methodology": None,
        "dataset_or_setting": None,
        "key_findings": "Quantization halves VRAM usage.",
        "limitations": None,
        "supporting_passage": None,
        "evidence_type": "empirical",
        "relevance_score": 0.8,
        "relevance_explanation": "Covers VRAM reduction.",
        "extraction_confidence": "medium",
        "is_relevant": True,
    }
    extractor = EvidenceExtractor(
        _fake_llm([RuntimeError("boom"), good_payload]),
        concurrency=1,
    )
    batch = await extractor.extract_batch(
        [_make_ranked("W-FAIL"), _make_ranked("W-OK")],
        main_question="How much VRAM do SLMs need?",
        subquestions=["What VRAM is required?"],
    )

    assert batch.failed_source_keys == ["openalex:W-FAIL"]
    assert len(batch.evidence_items) == 1
    assert batch.evidence_items[0].source_key == "openalex:W-OK"


async def test_evidence_repository_persists_linked_evidence(
    db_session: AsyncSession,
) -> None:
    """EvidenceRepository saves Evidence linked to persisted Source rows."""
    session_repo = ResearchSessionRepository(db_session)
    session = await session_repo.create(question="How much VRAM do local SLMs need?")

    ranked = _make_ranked("W1", abstract="Quantization halves VRAM usage.")
    src_repo = SourceRepository(db_session)
    saved_sources = await src_repo.save_ranked_sources(session.id, [ranked])
    source_id_map = {"openalex:W1": saved_sources[0].id}

    payload = {
        "research_objective": "Measure quantized VRAM",
        "methodology": "4-bit quantization",
        "dataset_or_setting": "RTX 4090",
        "key_findings": "4-bit quantization cuts VRAM by 50%.",
        "limitations": None,
        "supporting_passage": "Quantization halves VRAM usage.",
        "evidence_type": "benchmark",
        "relevance_score": 0.92,
        "relevance_explanation": "Directly measures VRAM.",
        "extraction_confidence": "high",
        "is_relevant": True,
    }
    extractor = EvidenceExtractor(_fake_llm([payload]))
    batch = await extractor.extract_batch(
        [ranked],
        main_question=session.question,
        subquestions=["What VRAM is required?"],
    )

    ev_repo = EvidenceRepository(db_session)
    saved_ev = await ev_repo.save_evidence_items(
        session_id=session.id,
        items=batch.evidence_items,
        source_id_map=source_id_map,
    )
    loaded = await ev_repo.list_for_session(session.id)

    assert len(saved_ev) == 1
    assert len(loaded) == 1
    assert loaded[0].source_id == saved_sources[0].id
    assert loaded[0].has_missing_fields is True
    assert loaded[0].missing_fields == ["limitations"]
