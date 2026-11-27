"""Repository for persisting CitationCheck and Report rows."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.research import CitationCheck, Report
from app.schemas.report import CitationCheckResult, ResearchReportOutput


class ReportRepository:
    """Data access methods for citation checks and final research reports."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def save_citation_checks(
        self,
        *,
        session_id: UUID,
        checks: list[CitationCheckResult],
        source_id_map: dict[str, UUID],
    ) -> list[CitationCheck]:
        """Persist CitationCheck records for a session."""
        saved: list[CitationCheck] = []
        for item in checks:
            row = CitationCheck(
                session_id=session_id,
                source_id=source_id_map.get(item.source_key),
                citation_text=item.citation_text,
                doi_checked=item.doi_checked,
                exists_in_dataset=item.exists_in_dataset,
                doi_format_valid=item.doi_format_valid,
                doi_resolved=item.doi_resolved,
                metadata_matches=item.metadata_matches,
                title_match=item.title_match,
                year_match=item.year_match,
                author_match=item.author_match,
                status=item.status,
                notes=item.notes,
            )
            self._db.add(row)
            saved.append(row)

        await self._db.commit()
        return saved

    async def save_report(
        self,
        *,
        session_id: UUID,
        report: ResearchReportOutput,
        prompt_version: str = "v1",
    ) -> Report:
        """Persist the final ResearchReportOutput for a session."""
        row = Report(
            session_id=session_id,
            title=report.title,
            executive_summary=report.executive_summary,
            research_question=report.research_question,
            scope=report.scope,
            methodology_summary=report.methodology_summary,
            process_summary=report.process_summary,
            key_findings=[f.model_dump() for f in report.key_findings],
            consensus_findings=report.consensus_findings,
            contradictory_findings=report.contradictory_findings,
            research_gaps=report.research_gaps,
            limitations=report.limitations,
            conclusion=report.conclusion,
            recommendations=report.recommendations,
            references=[r.model_dump() for r in report.references],
            citation_summary=report.citation_summary.model_dump(),
            coverage_summary=report.coverage_summary,
            total_sources_found=report.total_sources_found,
            total_sources_used=report.total_sources_used,
            total_evidence_items=report.total_evidence_items,
            total_claims=report.total_claims,
            contradictions_found=report.contradictions_found,
            iterations_completed=report.iterations_completed,
            research_stopped_reason=report.research_stopped_reason,
            generator_model=report.generator_model,
            generation_prompt_version=prompt_version,
        )
        self._db.add(row)
        await self._db.commit()
        await self._db.refresh(row)
        return row

    async def get_by_session_id(self, session_id: UUID) -> Report | None:
        """Fetch the persisted report for a session, or None if not yet generated."""
        result = await self._db.execute(select(Report).where(Report.session_id == session_id))
        return result.scalar_one_or_none()
