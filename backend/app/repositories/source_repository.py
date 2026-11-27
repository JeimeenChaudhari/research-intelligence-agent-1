"""Repository for persisting SearchQuery, Source, and SourceProviderRecord rows."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.research import SearchQuery, Source, SourceProviderRecord
from app.schemas.retrieval import QueryExecutionResult, RankedSource


class SourceRepository:
    """Persists search query telemetry and ranked deduplicated sources."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def save_queries(
        self,
        session_id: UUID,
        executions: list[QueryExecutionResult],
        *,
        iteration: int = 1,
        subquestion_ids: dict[int, UUID] | None = None,
    ) -> list[SearchQuery]:
        """Persist executed search queries, skipping any already stored for this session."""
        existing_stmt = select(SearchQuery.query_text, SearchQuery.provider).where(
            SearchQuery.session_id == session_id
        )
        existing_rows = await self._db.execute(existing_stmt)
        seen = {(row[0], row[1]) for row in existing_rows.all()}

        created: list[SearchQuery] = []
        for item in executions:
            if (item.query_text, item.provider) in seen:
                continue
            seen.add((item.query_text, item.provider))
            subq_id = (
                subquestion_ids.get(item.subquestion_index)
                if subquestion_ids and item.subquestion_index is not None
                else None
            )
            record = SearchQuery(
                session_id=session_id,
                query_text=item.query_text,
                provider=item.provider,
                iteration=iteration,
                subquestion_id=subq_id,
                results_count=item.results_count,
                executed_at=item.executed_at,
                duration_ms=item.duration_ms,
                status=item.status,
                error_message=item.error_message,
            )
            self._db.add(record)
            created.append(record)

        await self._db.commit()
        return created

    async def save_ranked_sources(
        self,
        session_id: UUID,
        ranked_sources: list[RankedSource],
    ) -> list[Source]:
        """Persist ranked sources and their per-provider provenance records."""
        saved_sources: list[Source] = []
        for item in ranked_sources:
            src = item.source
            source_row = Source(
                session_id=session_id,
                title=src.title,
                abstract=src.abstract,
                authors=[a.model_dump() for a in src.authors],
                publication_year=src.publication_year,
                publication_date=src.publication_date,
                doi=src.doi,
                venue=src.venue,
                url=src.url,
                citation_count=src.citation_count,
                publication_type=src.publication_type,
                primary_provider=src.provider,
                provider_ids=src.provider_ids,
                has_abstract=src.has_abstract,
                has_doi=src.has_doi,
                metadata_completeness=Decimal(str(src.metadata_completeness)),
                relevance_score=Decimal(str(item.relevance_score)),
                relevance_factors=item.relevance_factors,
            )
            self._db.add(source_row)
            await self._db.flush()

            for prov, pid in src.provider_ids.items():
                self._db.add(
                    SourceProviderRecord(
                        source_id=source_row.id,
                        session_id=session_id,
                        provider=prov,
                        provider_id=pid,
                        source_url=src.url if prov == src.provider else None,
                        raw_metadata=src.raw_metadata if prov == src.provider else {},
                    )
                )
            saved_sources.append(source_row)

        await self._db.commit()
        return saved_sources

    async def list_sources_for_session(self, session_id: UUID) -> list[Source]:
        """Fetch all persisted sources for a session ordered by relevance_score descending."""
        stmt = (
            select(Source)
            .where(Source.session_id == session_id)
            .order_by(Source.relevance_score.desc())
        )
        result = await self._db.execute(stmt)
        return list(result.scalars().all())
