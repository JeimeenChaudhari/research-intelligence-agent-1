# Project Status
# Research Intelligence Agent

**Last updated:** 2026-11-27  
**Current phase:** Phase 14 — Evaluation, Hardening & Deployment  
**Overall status:** 🟢 Phase 14 Complete — Ready for Live Deployment & Final Review

---

## Phase History

| Phase | Status | Completed |
|-------|--------|-----------|
| Phase 0 — Planning & Architecture | ✅ Approved | 2026-11-26 |
| Phase 1 — Foundation | ✅ Approved | 2026-11-26 |
| Phase 2 — Database | ✅ Approved | 2026-11-27 |
| Phase 3 — Source Integrations | ✅ Approved | 2026-11-27 |
| Phase 4 — LLM Infrastructure | ✅ Approved | 2026-11-27 |
| Phase 5 — Research Planner | ✅ Approved | 2026-11-27 |
| Phase 6 — Retrieval & Ranking | ✅ Approved | 2026-11-27 |
| Phase 7 — Evidence Extraction | ✅ Approved | 2026-11-27 |
| Phase 8 — Coverage Evaluation | ✅ Approved | 2026-11-27 |
| Phase 9 — LangGraph Agent | ✅ Approved | 2026-11-27 |
| Phase 10 — Synthesis & Contradictions | ✅ Approved | 2026-11-27 |
| Phase 11 — Citations & Reports | ✅ Approved | 2026-11-27 |
| Phase 12 — Frontend | ✅ Approved | 2026-11-27 |
| Phase 13 — Full-Stack Integration | ✅ Approved | 2026-11-27 |
| Phase 14 — Evaluation & Deployment | 🟢 Complete (Awaiting Final Review) | 2026-11-27 |

---

## Current Implementation (Phase 2)

- Async SQLAlchemy 2.x engine, `async_sessionmaker`, `get_db()` dependency, and `check_db_connection()` (`backend/app/database/session.py`).
- `Settings.get_async_database_url()` normalizing `postgres://` / `postgresql://` and `sslmode=require` → `ssl=require` for `asyncpg` (`backend/app/config.py`).
- All 13 ORM models implemented (`backend/app/models/research.py`) with `UUID` PKs, UTC `DateTime(timezone=True)`, `JSON().with_variant(JSONB(), "postgresql")`, FKs, indexes, unique constraints, and `ck_contradiction_order` check constraint.
- Async Alembic configuration (`backend/alembic.ini`, `backend/migrations/env.py`) and initial migration (`backend/migrations/versions/0001_initial_schema.py`).
- `ResearchSessionRepository` (`backend/app/repositories/research_session.py`) with CRUD, pagination, `request_cancellation()`, and `mark_interrupted_sessions()`.
- `lifespan` startup hook (`backend/app/main.py`) marking stale `running` sessions as `interrupted` and disposing engine on shutdown.
- `GET /health` (`backend/app/api/health.py`) executing `SELECT 1` and returning `503` if DB is disconnected.
- Research Session API stubs (`backend/app/api/research.py`, `backend/app/schemas/research.py`): `POST /api/v1/research` (`202`), `GET /api/v1/research` (`200`), `GET /api/v1/research/{session_id}` (`200` / `404`).

---

## Current Implementation (Phase 3)

- `BaseSourceClient` contract, `SearchFilters`, `RawResult`, `NormalizedSource`, `normalize_doi()`, and `compute_completeness()` (`backend/app/sources/base.py`).
- `ResilientSourceTransport` (`backend/app/sources/http_client.py`) with per-provider `AsyncRateLimiter`, `TTLCache`, timeouts, and bounded exponential backoff retries on transient HTTP errors (`429`, `5xx`, timeouts/transport errors) while failing fast on permanent `4xx` errors.
- Four academic source clients:
  - `OpenAlexClient` (`backend/app/sources/openalex.py`) with inverted-index abstract reconstruction
  - `SemanticScholarClient` (`backend/app/sources/semantic_scholar.py`) supporting unauthenticated tier and optional `SEMANTIC_SCHOLAR_API_KEY`
  - `ArxivClient` (`backend/app/sources/arxiv.py`) with Atom XML parsing and date filtering
  - `CrossrefClient` (`backend/app/sources/crossref.py`) with search, DOI resolution (`get_paper`), and JATS tag stripping
- Deterministic `deduplicate_sources()` (`backend/app/retrieval/deduplicator.py`) using DOI → `(provider, provider_id)` → normalized title + year + first author last name.

---

## Current Implementation (Phase 4)

- Centralized `LLMClient` abstraction (`backend/app/services/llm.py`) wrapping `google-genai` so agent nodes never call the Gemini SDK directly.
- `generate_structured()` with Gemini JSON schema mode, Pydantic validation, `json_repair` fallback for malformed JSON, and bounded retries with validation error feedback.
- `generate_text()` with bounded exponential backoff retries on transient API errors (`429`, `5xx`, timeouts) and fail-fast on permanent errors or missing `GEMINI_API_KEY`.
- Token usage tracking (`LLMUsage`, `StructuredLLMResult`, `TextLLMResult`) and `LLMError` / `LLMOutputError` exceptions (`backend/app/exceptions.py`).

---

## Current Implementation (Phase 5)

- Planner Pydantic schemas (`backend/app/schemas/planner.py`): `ResearchPlanOutput` and `SubquestionPlan` with duplicate-subquestion validation, ambiguity flags, clarification questions, and source provider selection.
- `ResearchPlanner` node (`backend/app/research/nodes/planner.py`) using `LLMClient.generate_structured()` with prompt-injection-aware system instructions.
- `ResearchPlanRepository` (`backend/app/repositories/research_plan.py`) persisting `ResearchPlan` and ordered `ResearchSubquestion` rows to PostgreSQL.

---

## Current Implementation (Phase 6)

- Retrieval schemas (`backend/app/schemas/retrieval.py`): `PlannedSearchQuery`, `GeneratedQueriesOutput`, `QueryExecutionResult`, and `RankedSource`.
- `QueryGenerator` (`backend/app/research/nodes/query_generator.py`) for deterministic initial queries and LLM-driven gap-targeted queries while skipping already-executed `(query, provider)` pairs.
- `SearchExecutor` (`backend/app/research/nodes/search_executor.py`) orchestrating concurrent `asyncio.gather` searches across providers with isolated per-provider error handling and latency telemetry.
- Deterministic heuristic `rank_sources()` (`backend/app/retrieval/ranker.py`) with documented weights (`query_match=0.35`, `subquestion_match=0.25`, `recency=0.20`, `citation=0.10`, `completeness=0.10`) and a 20% missing-abstract penalty.
- `SourceRepository` (`backend/app/repositories/source_repository.py`) persisting `SearchQuery`, `Source`, and `SourceProviderRecord` rows.

---

## Current Implementation (Phase 7)

- Evidence schemas (`backend/app/schemas/evidence.py`): `LLMExtractedEvidence` and `ExtractedEvidence` with explicit `has_missing_fields` and `missing_fields` tracking.
- `EvidenceExtractor` (`backend/app/research/nodes/evidence_extractor.py`) with 2000-char abstract truncation, untrusted-data prompt-injection framing, bounded concurrency (`Semaphore(5)`), missing-abstract skipping, and per-source failure isolation.
- `EvidenceRepository` (`backend/app/repositories/evidence_repository.py`) persisting `Evidence` rows linked to `Source` and `ResearchSubquestion` UUIDs.

---

## Current Implementation (Phase 8)

- Evaluation schemas (`backend/app/schemas/evaluation.py`): `SubquestionCoverage`, `CoverageEvaluation` (marked `is_heuristic=True`), `ResearchGap`, and `GapAnalysisOutput`.
- Deterministic `evaluate_coverage()` (`backend/app/evaluation/coverage.py`) scoring subquestions (`>=2` relevant items = `covered`, `1` = `partial`, `0` = `uncovered`) against configurable threshold (`0.70`).
- `GapAnalyzer` (`backend/app/research/nodes/gap_analyzer.py`) characterizing missing evidence via `LLMClient` only when incomplete subquestions exist.
- `ResearchPlanRepository.update_subquestion_coverage()` persisting `evidence_count`, `is_covered`, and `coverage_notes` to PostgreSQL.

---

## Current Implementation (Phase 9)

- `ResearchState` TypedDict (`backend/app/research/state.py`) and deterministic conditional routing (`backend/app/research/routing.py`) enforcing `is_cancelled`, `timeout_seconds`, `max_iterations`, `max_sources`, `search_saturation`, and `coverage_threshold`.
- Single LangGraph `StateGraph` (`backend/app/research/graph.py`) wiring planner → query generator → search executor → deduplicate & rank → evidence extractor → coverage evaluator → conditional gap loop / synthesis → completion handler.
- `run_research_workflow()` (`backend/app/research/workflow.py`) with `MemorySaver` checkpointing, incremental PostgreSQL progress updates, `AgentExecutionLog` persistence, and cooperative cancellation checks between nodes.
- REST endpoints: `GET /api/v1/research/{session_id}/progress` and `POST /api/v1/research/{session_id}/cancel` (`202` / `409`).

---

## Current Implementation (Phase 10)

- Synthesis & contradiction schemas (`backend/app/schemas/synthesis.py`): `SynthesizedClaim`, `SynthesisOutput`, `DetectedContradiction`, and `ContradictionAnalysisOutput`.
- `EvidenceSynthesizer` (`backend/app/research/nodes/evidence_synthesizer.py`) generating grounded claims and rejecting hallucinated evidence keys (`LLMOutputError`).
- `ContradictionAnalyzer` (`backend/app/research/nodes/contradiction_analyzer.py`) distinguishing `direct`, `partial`, `methodological`, and `metric_difference` disagreements and deduplicating pairs.
- `SynthesisRepository` (`backend/app/repositories/synthesis_repository.py`) persisting `Claim`, `ClaimEvidence`, and `Contradiction` (enforcing `evidence_a_id < evidence_b_id`).
- Wired `EvidenceSynthesizer` & `ContradictionAnalyzer` into `StateGraph` (`graph.py`) and added `GET /plan`, `GET /sources`, and `GET /sources/{source_id}` endpoints.

---

## Current Implementation (Phase 11)

- Citation & report schemas (`backend/app/schemas/report.py`).
- 6-stage `CitationVerifier` (`backend/app/citations/verifier.py`) checking DOI format, dataset existence, best-effort Crossref resolution, metadata consistency, evidence linkage, and honest status (`verified`, `partially_supported`, `unverified`, `unsupported`, `invalid`).
- `ReportGenerator` (`backend/app/reports/generator.py`) assembling narrative sections via `LLMClient` with deterministic references mapped to dataset sources and mandatory disclosures (abstract-only, stop reason, unverified citations).
- `ReportRepository` (`backend/app/repositories/report_repository.py`) persisting `CitationCheck` and `Report` rows.
- Wired `CitationVerifier` & `ReportGenerator` into `StateGraph` (`graph.py`) and added `GET /evidence` and `GET /report` (`200` / `404` / `409`).

---

## Current Implementation (Phase 14)

- 30-question evaluation dataset (`evals/datasets/v1_questions.json`), deterministic metrics module (`evals/runner/metrics.py`), and CLI runner (`evals/runner/run_evals.py`).
- Production hardening: `/docs`, `/redoc`, and `/openapi.json` disabled when `ENVIRONMENT=production` (`backend/app/main.py`).
- Deployment & CI: `backend/Dockerfile`, `backend/railway.json`, `.github/workflows/ci.yml`, and finalized `README.md`.

---

## Tests Executed & Actual Results

- Backend: `uv run ruff check app/ tests/ migrations/` → **All checks passed**; `uv run pytest tests/ -v --cov=app` → **82 passed** (including `tests/test_evals_runner.py`)
- Eval dataset validation: `uv run python ../evals/runner/run_evals.py --mode validate` → **30 questions validated**
- Frontend: `npm run lint` and `npm run build` → **Passed**
- **Note:** Live Railway/Vercel deployment and live `--mode live` Gemini evaluation runs have not been executed in this local session (require user hosting accounts & live API quota).

---

## Blockers / Pending User Action

- Push to GitHub and connect Railway (`backend/`) + Vercel (`frontend/`) when ready to go live.
