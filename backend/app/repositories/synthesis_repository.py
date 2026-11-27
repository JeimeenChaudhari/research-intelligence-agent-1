"""Repository for persisting Claims, ClaimEvidence, and Contradictions."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.research import Claim, ClaimEvidence, Contradiction
from app.schemas.synthesis import DetectedContradiction, SynthesizedClaim


class SynthesisRepository:
    """Data access methods for synthesized claims and detected contradictions."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def save_claims(
        self,
        *,
        session_id: UUID,
        claims: list[SynthesizedClaim],
        evidence_id_map: dict[str, UUID],
        subquestion_id_map: dict[int, UUID] | None = None,
        model_used: str | None = None,
    ) -> list[Claim]:
        """Persist Claim rows and ClaimEvidence join rows."""
        saved: list[Claim] = []
        for item in claims:
            subq_id = (
                subquestion_id_map.get(item.subquestion_index)
                if subquestion_id_map and item.subquestion_index is not None
                else None
            )
            claim_row = Claim(
                session_id=session_id,
                subquestion_id=subq_id,
                claim_text=item.claim_text,
                claim_type=item.claim_type,
                confidence=item.confidence,
                uncertainty_note=item.uncertainty_note,
                synthesis_model=model_used,
            )
            self._db.add(claim_row)
            await self._db.flush()

            role = "opposing" if item.claim_type == "disputed" else "supporting"
            for ev_key in item.supporting_evidence_keys:
                ev_uuid = evidence_id_map.get(ev_key)
                if ev_uuid is None:
                    continue
                self._db.add(
                    ClaimEvidence(
                        claim_id=claim_row.id,
                        evidence_id=ev_uuid,
                        role=role,
                    )
                )
            saved.append(claim_row)

        await self._db.commit()
        return saved

    async def save_contradictions(
        self,
        *,
        session_id: UUID,
        contradictions: list[DetectedContradiction],
        evidence_id_map: dict[str, UUID],
        source_id_map: dict[str, UUID],
    ) -> list[Contradiction]:
        """Persist Contradiction rows, enforcing evidence_a_id < evidence_b_id."""
        saved: list[Contradiction] = []
        seen_pairs: set[tuple[UUID, UUID]] = set()

        for item in contradictions:
            ev_a = evidence_id_map.get(item.evidence_a_key)
            ev_b = evidence_id_map.get(item.evidence_b_key)
            src_a = source_id_map.get(item.evidence_a_key)
            src_b = source_id_map.get(item.evidence_b_key)
            if ev_a is None or ev_b is None or src_a is None or src_b is None or ev_a == ev_b:
                continue

            if ev_a > ev_b:
                ev_a, ev_b = ev_b, ev_a
                src_a, src_b = src_b, src_a

            if (ev_a, ev_b) in seen_pairs:
                continue
            seen_pairs.add((ev_a, ev_b))

            row = Contradiction(
                session_id=session_id,
                evidence_a_id=ev_a,
                evidence_b_id=ev_b,
                source_a_id=src_a,
                source_b_id=src_b,
                contradiction_type=item.contradiction_type,
                description=item.description,
                explanation=item.explanation,
                aspect=item.aspect,
            )
            self._db.add(row)
            saved.append(row)

        await self._db.commit()
        return saved

    async def list_claims(self, session_id: UUID) -> list[Claim]:
        """Return all persisted claims for a session."""
        result = await self._db.execute(select(Claim).where(Claim.session_id == session_id))
        return list(result.scalars().all())

    async def list_contradictions(self, session_id: UUID) -> list[Contradiction]:
        """Return all persisted contradictions for a session."""
        result = await self._db.execute(
            select(Contradiction).where(Contradiction.session_id == session_id)
        )
        return list(result.scalars().all())
