"""Repository for persisting Evidence records."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.research import Evidence
from app.schemas.evidence import ExtractedEvidence


class EvidenceRepository:
    """Data access methods for extracted Evidence rows."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def save_evidence_items(
        self,
        *,
        session_id: UUID,
        items: list[ExtractedEvidence],
        source_id_map: dict[str, UUID],
        subquestion_id_map: dict[int, UUID] | None = None,
        prompt_version: str = "v1",
    ) -> list[Evidence]:
        """Persist ExtractedEvidence items linked to valid Source and Subquestion UUIDs."""
        saved: list[Evidence] = []
        for item in items:
            source_uuid = source_id_map.get(item.source_key)
            if source_uuid is None:
                continue
            subq_uuid = (
                subquestion_id_map.get(item.subquestion_index)
                if subquestion_id_map and item.subquestion_index is not None
                else None
            )
            row = Evidence(
                session_id=session_id,
                source_id=source_uuid,
                subquestion_id=subq_uuid,
                research_objective=item.research_objective,
                methodology=item.methodology,
                dataset_or_setting=item.dataset_or_setting,
                key_findings=item.key_findings,
                limitations=item.limitations,
                supporting_passage=item.supporting_passage,
                evidence_type=item.evidence_type,
                relevance_score=Decimal(str(item.relevance_score)),
                relevance_explanation=item.relevance_explanation,
                extraction_confidence=item.extraction_confidence,
                has_missing_fields=item.has_missing_fields,
                missing_fields=item.missing_fields,
                extractor_model=item.extractor_model,
                extraction_prompt_version=prompt_version,
            )
            self._db.add(row)
            saved.append(row)

        await self._db.commit()
        for row in saved:
            await self._db.refresh(row)
        return saved

    async def list_for_session(
        self,
        session_id: UUID,
        *,
        subquestion_id: UUID | None = None,
    ) -> list[Evidence]:
        """Return persisted Evidence rows for a session, optionally filtered by subquestion."""
        stmt = select(Evidence).where(Evidence.session_id == session_id)
        if subquestion_id is not None:
            stmt = stmt.where(Evidence.subquestion_id == subquestion_id)
        stmt = stmt.order_by(Evidence.relevance_score.desc())
        result = await self._db.execute(stmt)
        return list(result.scalars().all())
