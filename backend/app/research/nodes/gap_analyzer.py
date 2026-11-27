"""Gap Analyzer node: characterizes missing evidence for uncovered subquestions."""

import structlog

from app.schemas.evaluation import CoverageEvaluation, GapAnalysisOutput, ResearchGap
from app.schemas.evidence import ExtractedEvidence
from app.services.llm import LLMClient, LLMUsage

logger = structlog.get_logger(__name__)

_GAP_SYSTEM_INSTRUCTION = (
    "You are an academic research gap analyzer. "
    "Given uncovered or partially covered subquestions and existing evidence summaries, "
    "identify what specific evidence is missing and suggest targeted academic search directions. "
    "Return only valid JSON matching the requested schema."
)


class GapAnalyzer:
    """Characterizes research gaps using LLMClient when coverage is insufficient."""

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm = llm_client

    async def analyze(
        self,
        *,
        main_question: str,
        evaluation: CoverageEvaluation,
        evidence_items: list[ExtractedEvidence],
        executed_queries: set[tuple[str, str]] | None = None,
    ) -> tuple[list[ResearchGap], LLMUsage | None]:
        """Identify gaps for uncovered or partially covered subquestions."""
        incomplete = [
            sq for sq in evaluation.subquestion_results if sq.status in {"uncovered", "partial"}
        ]
        if not incomplete:
            return [], None

        subq_lines = "\n".join(
            f"- [index={sq.subquestion_index}] ({sq.status}, count={sq.evidence_count}): "
            f"{sq.question_text}"
            for sq in incomplete
        )
        findings_summary = "\n".join(
            f"- [subq={e.subquestion_index}] {e.key_findings}"
            for e in evidence_items[:15]
            if e.is_relevant
        )
        prev_queries = sorted({q for q, _ in (executed_queries or set())})[:20]

        prompt = (
            f"Main Research Question: {main_question}\n\n"
            f"Incomplete Subquestions:\n{subq_lines}\n\n"
            f"Existing Relevant Findings:\n{findings_summary or 'None yet'}\n\n"
            f"Previously Executed Queries (avoid repeating): {prev_queries}\n\n"
            "For each incomplete subquestion, describe the specific missing evidence and "
            "provide 1 to 3 concise academic search query directions."
        )

        result = await self._llm.generate_structured(
            prompt,
            GapAnalysisOutput,
            system_instruction=_GAP_SYSTEM_INSTRUCTION,
        )
        logger.info(
            "Gap analysis completed",
            gaps_count=len(result.data.gaps),
            total_tokens=result.usage.total_tokens,
        )
        return result.data.gaps, result.usage
