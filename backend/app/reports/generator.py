"""Report Generator: assembles traceable, citation-verified research reports."""

import structlog

from app.schemas.evaluation import CoverageEvaluation
from app.schemas.planner import ResearchPlanOutput
from app.schemas.report import (
    CitationCheckResult,
    CitationSummary,
    LLMReportNarrative,
    ReportReferenceEntry,
    ResearchReportOutput,
)
from app.schemas.synthesis import DetectedContradiction, SynthesizedClaim
from app.services.llm import LLMClient, LLMUsage
from app.sources.base import NormalizedSource

logger = structlog.get_logger(__name__)

_ABSTRACT_ONLY_DISCLOSURE = (
    "This analysis is based on paper abstracts only; full-text methodology, "
    "experimental details, and results may differ from what was extractable."
)

_REPORT_SYSTEM_INSTRUCTION = (
    "You are an academic research report writer. "
    "Write a clear, objective, evidence-grounded research report based strictly on the "
    "provided claims, consensus findings, contradictions, and gaps. "
    "Never invent sources, statistics, or conclusions not supported by the input."
)


class ReportGenerator:
    """Generates structured research reports with deterministic references and disclosures."""

    def __init__(self, llm_client: LLMClient) -> None:
        self._llm = llm_client

    async def generate(
        self,
        *,
        question: str,
        plan: ResearchPlanOutput | None,
        sources: list[NormalizedSource],
        evidence_count: int,
        claims: list[SynthesizedClaim],
        consensus_findings: list[str],
        contradictions: list[DetectedContradiction],
        citation_checks: list[CitationCheckResult],
        citation_summary: CitationSummary,
        coverage: CoverageEvaluation | None,
        iterations_completed: int,
        stop_reason: str | None,
    ) -> tuple[ResearchReportOutput, LLMUsage]:
        """Generate narrative sections via LLM and attach verified references deterministically."""
        claims_text = "\n".join(
            f"- [{c.claim_type}/{c.confidence}] {c.claim_text} "
            f"(evidence: {', '.join(c.supporting_evidence_keys)})"
            for c in claims
        )
        contradictions_text = "\n".join(
            f"- [{con.contradiction_type}] {con.aspect}: {con.description} ({con.explanation})"
            for con in contradictions
        )

        prompt = (
            f"Research Question: {question}\n"
            f"Scope: {plan.scope if plan else 'Standard MVP abstract-only scope'}\n"
            f"Iterations Completed: {iterations_completed}\n"
            f"Stop Reason: {stop_reason or 'coverage_threshold_met'}\n\n"
            f"Synthesized Claims:\n{claims_text or 'Insufficient evidence collected.'}\n\n"
            f"Consensus Findings:\n{consensus_findings or ['None established']}\n\n"
            f"Contradictions:\n{contradictions_text or 'None detected'}\n\n"
            "Generate the structured report narrative."
        )

        result = await self._llm.generate_structured(
            prompt,
            LLMReportNarrative,
            system_instruction=_REPORT_SYSTEM_INSTRUCTION,
        )

        # Build deterministic references strictly from real dataset sources
        source_map = {f"{s.provider}:{s.provider_id}": s for s in sources}
        check_map = {c.source_key: c for c in citation_checks}
        references: list[ReportReferenceEntry] = []
        for idx, check in enumerate(citation_checks, start=1):
            src = source_map.get(check.source_key)
            if src is None:
                continue
            authors_str = ", ".join(a.name for a in src.authors[:3]) or "Unknown authors"
            references.append(
                ReportReferenceEntry(
                    ref_id=str(idx),
                    source_key=check.source_key,
                    title=src.title,
                    authors=authors_str,
                    year=src.publication_year,
                    doi=src.doi,
                    url=src.url,
                    citation_status=check_map[check.source_key].status,
                )
            )

        # Mandatory honest disclosures
        disclosures = [_ABSTRACT_ONLY_DISCLOSURE]
        if stop_reason and stop_reason != "coverage_threshold_met":
            disclosures.append(f"Research stopped due to: {stop_reason}.")
        if citation_summary.unverified > 0:
            disclosures.append(
                f"{citation_summary.unverified} citation(s) exist in the dataset but could not "
                "be externally resolved via Crossref and remain marked as 'unverified'."
            )
        combined_limitations = f"{result.data.limitations}\n\n" + " ".join(disclosures)

        report = ResearchReportOutput(
            title=result.data.title,
            executive_summary=result.data.executive_summary,
            research_question=question,
            scope=plan.scope if plan else None,
            methodology_summary=result.data.methodology_summary,
            process_summary=result.data.process_summary,
            key_findings=result.data.key_findings,
            consensus_findings=consensus_findings,
            contradictory_findings=[c.model_dump() for c in contradictions],
            research_gaps=result.data.research_gaps,
            limitations=combined_limitations,
            conclusion=result.data.conclusion,
            recommendations=result.data.recommendations,
            references=references,
            citation_summary=citation_summary,
            coverage_summary=coverage.model_dump(
                include={
                    "coverage_score",
                    "coverage_threshold",
                    "total_subquestions",
                    "covered_count",
                    "partial_count",
                    "uncovered_count",
                    "is_heuristic",
                }
            )
            if coverage
            else {},
            total_sources_found=len(sources),
            total_sources_used=len(references),
            total_evidence_items=evidence_count,
            total_claims=len(claims),
            contradictions_found=len(contradictions),
            iterations_completed=iterations_completed,
            research_stopped_reason=stop_reason,
            generator_model=result.usage.model,
        )
        logger.info("Research report generated", references_count=len(references))
        return report, result.usage
