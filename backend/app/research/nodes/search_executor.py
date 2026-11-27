"""Search Executor node: orchestrates concurrent multi-provider academic searches."""

import asyncio
import time
from datetime import UTC, datetime

import structlog

from app.schemas.retrieval import PlannedSearchQuery, QueryExecutionResult
from app.sources.base import BaseSourceClient, NormalizedSource, SearchFilters

logger = structlog.get_logger(__name__)


class SearchExecutor:
    """Executes PlannedSearchQuery items concurrently across registered providers."""

    def __init__(self, clients: dict[str, BaseSourceClient]) -> None:
        self._clients = clients

    async def execute(
        self,
        queries: list[PlannedSearchQuery],
        *,
        filters: SearchFilters | None = None,
    ) -> tuple[list[NormalizedSource], list[QueryExecutionResult]]:
        """Run all queries concurrently; isolate per-query/provider failures."""
        if not queries:
            return [], []

        tasks = [self._execute_one(query, filters=filters) for query in queries]
        outcomes = await asyncio.gather(*tasks)

        all_sources: list[NormalizedSource] = []
        telemetry: list[QueryExecutionResult] = []
        for sources, exec_result in outcomes:
            all_sources.extend(sources)
            telemetry.append(exec_result)

        return all_sources, telemetry

    async def _execute_one(
        self,
        query: PlannedSearchQuery,
        *,
        filters: SearchFilters | None,
    ) -> tuple[list[NormalizedSource], QueryExecutionResult]:
        client = self._clients.get(query.provider)
        started = time.monotonic()
        executed_at = datetime.now(UTC)

        if client is None:
            return [], QueryExecutionResult(
                query_text=query.query_text,
                provider=query.provider,
                subquestion_index=query.subquestion_index,
                status="failed",
                results_count=0,
                duration_ms=0,
                executed_at=executed_at,
                error_message=f"Provider '{query.provider}' is not registered.",
            )

        try:
            normalized = await client.search_normalized(query.query_text, filters=filters)
            duration_ms = int((time.monotonic() - started) * 1000)
            return normalized, QueryExecutionResult(
                query_text=query.query_text,
                provider=query.provider,
                subquestion_index=query.subquestion_index,
                status="completed",
                results_count=len(normalized),
                duration_ms=duration_ms,
                executed_at=executed_at,
            )
        except Exception as exc:
            duration_ms = int((time.monotonic() - started) * 1000)
            logger.warning(
                "Provider search failed",
                provider=query.provider,
                query=query.query_text,
                error=str(exc),
            )
            return [], QueryExecutionResult(
                query_text=query.query_text,
                provider=query.provider,
                subquestion_index=query.subquestion_index,
                status="failed",
                results_count=0,
                duration_ms=duration_ms,
                executed_at=executed_at,
                error_message=str(exc),
            )
