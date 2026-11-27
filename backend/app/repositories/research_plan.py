"""Repository for persisting ResearchPlan and ResearchSubquestion records."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.research import ResearchPlan, ResearchSubquestion
from app.schemas.evaluation import CoverageEvaluation
from app.schemas.planner import ResearchPlanOutput


class ResearchPlanRepository:
    """Data access methods for ResearchPlan and ResearchSubquestion."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def save_plan(
        self,
        session_id: UUID,
        plan_output: ResearchPlanOutput,
    ) -> ResearchPlan:
        """Persist a validated ResearchPlanOutput and its subquestions."""
        plan = ResearchPlan(
            session_id=session_id,
            main_question=plan_output.main_question,
            research_objectives=plan_output.research_objectives,
            scope=plan_output.scope,
            comparison_dimensions=plan_output.comparison_dimensions,
            required_evidence=plan_output.required_evidence,
            suggested_sources=list(plan_output.suggested_sources),
            date_relevance=plan_output.date_relevance,
            research_strategy=plan_output.research_strategy,
            potential_gaps=plan_output.potential_gaps,
            raw_plan_json=plan_output.model_dump(mode="json"),
        )
        self._db.add(plan)
        await self._db.flush()

        for idx, subq in enumerate(plan_output.subquestions):
            self._db.add(
                ResearchSubquestion(
                    plan_id=plan.id,
                    session_id=session_id,
                    question_text=subq.question_text,
                    order_index=idx,
                )
            )

        await self._db.commit()
        await self._db.refresh(plan)
        return plan

    async def get_by_session_id(self, session_id: UUID) -> ResearchPlan | None:
        """Fetch a research plan with its ordered subquestions for a session."""
        stmt = (
            select(ResearchPlan)
            .where(ResearchPlan.session_id == session_id)
            .options(selectinload(ResearchPlan.subquestions))
        )
        result = await self._db.execute(stmt)
        return result.scalar_one_or_none()

    async def update_subquestion_coverage(
        self,
        session_id: UUID,
        evaluation: CoverageEvaluation,
    ) -> None:
        """Persist heuristic subquestion coverage counts and notes to PostgreSQL."""
        plan = await self.get_by_session_id(session_id)
        if plan is None:
            return

        by_index = {sq.order_index: sq for sq in plan.subquestions}
        for cov in evaluation.subquestion_results:
            row = by_index.get(cov.subquestion_index)
            if row is None:
                continue
            row.evidence_count = cov.evidence_count
            row.is_covered = cov.status == "covered"
            row.coverage_notes = cov.notes

        await self._db.commit()
