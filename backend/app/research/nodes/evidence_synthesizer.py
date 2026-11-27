"""Evidence Synthesizer node: generates evidence-grounded claims."""

import structlog

from app.exceptions import LLMOutputError
from app.schemas.evidence import ExtractedEvidence
from app.schemas.synthesis import SynthesisOutput, SynthesizedClaim
from app.services.llm import LLMClient, LLMUsage

logger = structlog.get_logger(__name__)

_SYNTHESIS_SYSTEM_INSTRUCTION = (
    "You are an academic research synthesizer. "
    "Synthesize findings strictly from the provided extracted evidence items. "
    "Every claim MUST cite one or more valid evidence_key values from the input. "
    "Never invent findings or evidence keys. Distinguish consensus from disputed or "
    "inferred claims, and flag uncertainty whenever evidence is limited or abstract-only."
)


class EvidenceSynthesizer:
    """Synthesizes evidence items into traceable, validated claims."""

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm = llm_client

    async def synthesize(
        self,
        *,
        main_question: str,
        subquestions: list[str],
        evidence_items: list[ExtractedEvidence],
    ) -> tuple[SynthesisOutput, LLMUsage | None]:
        """Generate claims from relevant evidence items and validate provenance."""
        relevant = [e for e in evidence_items if e.is_relevant]
        if not relevant:
            return (
                SynthesisOutput(
                    claims=[],
                    consensus_findings=[],
                    overall_limitations_note=(
                        "Insufficient relevant evidence was collected to synthesize claims."
                    ),
                ),
                None,
            )

        valid_keys = {e.source_key for e in relevant}
        evidence_lines = "\n".join(
            f"- evidence_key={e.source_key} | subq={e.subquestion_index} | "
            f"type={e.evidence_type} | findings={e.key_findings}"
            for e in relevant
        )
        subq_lines = "\n".join(f"- [{i}] {q}" for i, q in enumerate(subquestions))

        prompt = (
            f"Main Research Question: {main_question}\n\n"
            f"Subquestions:\n{subq_lines}\n\n"
            f"Extracted Evidence Items:\n{evidence_lines}\n\n"
            "Synthesize concise claims grounded in the evidence_key values above. "
            "Do not force consensus where studies disagree."
        )

        result = await self._llm.generate_structured(
            prompt,
            SynthesisOutput,
            system_instruction=_SYNTHESIS_SYSTEM_INSTRUCTION,
        )

        validated_claims: list[SynthesizedClaim] = []
        for claim in result.data.claims:
            kept_keys = [k for k in claim.supporting_evidence_keys if k in valid_keys]
            if not kept_keys:
                raise LLMOutputError(
                    f"Synthesized claim referenced only unknown evidence keys: "
                    f"{claim.supporting_evidence_keys}"
                )
            validated_claims.append(
                claim.model_copy(update={"supporting_evidence_keys": kept_keys})
            )

        validated = result.data.model_copy(update={"claims": validated_claims})
        logger.info(
            "Evidence synthesis completed",
            claims_count=len(validated.claims),
            consensus_count=len(validated.consensus_findings),
            total_tokens=result.usage.total_tokens,
        )
        return validated, result.usage
