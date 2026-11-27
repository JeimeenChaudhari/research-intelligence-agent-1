"""Contradiction Analyzer node: detects and explains disagreements across evidence."""

import structlog

from app.schemas.evidence import ExtractedEvidence
from app.schemas.synthesis import ContradictionAnalysisOutput, DetectedContradiction
from app.services.llm import LLMClient, LLMUsage

logger = structlog.get_logger(__name__)

_CONTRADICTION_SYSTEM_INSTRUCTION = (
    "You are an academic contradiction analyst. "
    "Compare the provided evidence items and identify genuine disagreements, "
    "partial contradictions, or methodological/metric differences. "
    "Do not force contradictions where differences are simply different scopes, "
    "and do not invent evidence keys."
)


class ContradictionAnalyzer:
    """Identifies and deduplicates contradictions across extracted evidence."""

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm = llm_client

    async def analyze(
        self,
        *,
        main_question: str,
        evidence_items: list[ExtractedEvidence],
    ) -> tuple[list[DetectedContradiction], LLMUsage | None]:
        """Detect contradictions across relevant evidence items."""
        relevant = [e for e in evidence_items if e.is_relevant]
        if len(relevant) < 2:
            return [], None

        valid_keys = {e.source_key for e in relevant}
        evidence_lines = "\n".join(
            f"- evidence_key={e.source_key} | methodology={e.methodology or 'N/A'} | "
            f"dataset={e.dataset_or_setting or 'N/A'} | findings={e.key_findings}"
            for e in relevant
        )

        prompt = (
            f"Main Research Question: {main_question}\n\n"
            f"Evidence Items:\n{evidence_lines}\n\n"
            "Identify any direct, partial, methodological, or metric-difference contradictions "
            "between pairs of evidence_key items, and explain why they may disagree."
        )

        result = await self._llm.generate_structured(
            prompt,
            ContradictionAnalysisOutput,
            system_instruction=_CONTRADICTION_SYSTEM_INSTRUCTION,
        )

        deduped: list[DetectedContradiction] = []
        seen_pairs: set[tuple[str, str]] = set()
        for item in result.data.contradictions:
            a, b = item.evidence_a_key, item.evidence_b_key
            if a == b or a not in valid_keys or b not in valid_keys:
                continue
            pair = (a, b) if a < b else (b, a)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            deduped.append(
                item.model_copy(update={"evidence_a_key": pair[0], "evidence_b_key": pair[1]})
            )

        logger.info(
            "Contradiction analysis completed",
            contradictions_found=len(deduped),
            total_tokens=result.usage.total_tokens,
        )
        return deduped, result.usage
