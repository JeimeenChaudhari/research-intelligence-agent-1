"""Query Generator node: builds initial and gap-targeted provider queries."""

from app.schemas.planner import ResearchPlanOutput
from app.schemas.retrieval import GeneratedQueriesOutput, PlannedSearchQuery, ProviderName
from app.services.llm import LLMClient, LLMUsage

_DEFAULT_PROVIDERS: tuple[ProviderName, ...] = ("openalex", "semantic_scholar", "arxiv")


class QueryGenerator:
    """Generates deduplicated search queries across configured academic providers."""

    def __init__(self, llm_client: LLMClient | None = None) -> None:
        self._llm = llm_client

    def generate_initial_queries(
        self,
        plan: ResearchPlanOutput,
        *,
        executed_queries: set[tuple[str, str]] | None = None,
        max_queries_per_provider: int = 10,
    ) -> list[PlannedSearchQuery]:
        """Build initial provider queries deterministically from the ResearchPlanOutput."""
        seen = set(executed_queries or set())
        providers: list[ProviderName] = list(plan.suggested_sources) or list(_DEFAULT_PROVIDERS)
        per_provider_count: dict[str, int] = {p: 0 for p in providers}
        planned: list[PlannedSearchQuery] = []

        for idx, subq in enumerate(plan.subquestions):
            for raw_q in subq.initial_queries:
                q_text = " ".join(raw_q.strip().split())
                if len(q_text) < 2:
                    continue
                for provider in providers:
                    if per_provider_count[provider] >= max_queries_per_provider:
                        continue
                    key = (q_text.lower(), provider)
                    if key in seen:
                        continue
                    seen.add(key)
                    per_provider_count[provider] += 1
                    planned.append(
                        PlannedSearchQuery(
                            query_text=q_text,
                            provider=provider,
                            subquestion_index=idx,
                            rationale=subq.rationale,
                        )
                    )
        return planned

    async def generate_gap_queries(
        self,
        *,
        main_question: str,
        gap_descriptions: list[str],
        providers: list[ProviderName],
        executed_queries: set[tuple[str, str]] | None = None,
        subquestion_index: int | None = None,
    ) -> tuple[list[PlannedSearchQuery], LLMUsage | None]:
        """Use LLMClient to generate targeted queries for uncovered research gaps."""
        if not gap_descriptions:
            return [], None
        if self._llm is None:
            raise ValueError("LLMClient is required for gap-targeted query generation.")

        seen = set(executed_queries or set())
        executed_list = sorted({q for q, _ in seen})[:20]
        prompt = (
            "Generate concise academic search queries to fill the following research gaps.\n\n"
            f"Main Question: {main_question}\n"
            f"Gaps:\n- " + "\n- ".join(gap_descriptions) + "\n\n"
            f"Avoid repeating these already-executed queries: {executed_list}\n"
            "Return 2 to 6 distinct, keyword-focused academic search queries."
        )
        result = await self._llm.generate_structured(prompt, GeneratedQueriesOutput)

        planned: list[PlannedSearchQuery] = []
        for raw_q in result.data.queries:
            q_text = " ".join(raw_q.strip().split())
            if len(q_text) < 2:
                continue
            for provider in providers:
                key = (q_text.lower(), provider)
                if key in seen:
                    continue
                seen.add(key)
                planned.append(
                    PlannedSearchQuery(
                        query_text=q_text,
                        provider=provider,
                        subquestion_index=subquestion_index,
                        rationale="Gap-targeted refinement",
                    )
                )
        return planned, result.usage
