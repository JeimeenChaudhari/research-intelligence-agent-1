# Development Roadmap
# Research Intelligence Agent

**Version:** 0.1 — Phase 0  
**Date:** 2026-11-26

---

## Milestone Summary

| Phase | Name | Duration Estimate | Gate |
|-------|------|------------------|------|
| 0 | Planning & Architecture | 1–2 days | ✅ Approval required |
| 1 | Development Environment & Foundation | 1–2 days | Tests pass |
| 2 | Database & Persistence | 2–3 days | DB connected, migrations run |
| 3 | Research Source Integrations | 3–5 days | 4 providers tested |
| 4 | LLM Infrastructure | 1–2 days | Structured output validated |
| 5 | Research Planner | 1–2 days | Planner tested on 5 question types |
| 6 | Retrieval & Source Ranking | 2–3 days | Multi-source pipeline works |
| 7 | Evidence Extraction | 2–3 days | Extraction schema validated |
| 8 | Research Evaluation & Gap Analysis | 1–2 days | Coverage scoring tested |
| 9 | LangGraph Agent | 3–5 days | End-to-end graph runs |
| 10 | Synthesis & Contradiction Analysis | 2–3 days | Claims linked to evidence |
| 11 | Citation Verification & Report Generation | 2–3 days | Report generated, citations checked |
| 12 | Frontend | 3–5 days | All pages built |
| 13 | Full-Stack Integration | 2–3 days | Real research submittable |
| 14 | Evaluation, Hardening & Deployment | 3–5 days | Live deployment |

**Total estimate:** 30–50 development days (depending on session length and debugging time)

---

## Phase 0 — Planning & Architecture
**Goal:** Produce complete documentation before writing a single line of application code.

### Deliverables
- [x] PRD.md
- [x] ARCHITECTURE.md
- [x] DATABASE_SCHEMA.md
- [x] API.md
- [x] AGENT_WORKFLOW.md
- [x] ROADMAP.md
- [x] EVALUATION_PLAN.md
- [x] SECURITY.md
- [x] AGENTS.md (initial)
- [x] PROJECT_STATUS.md

### Acceptance Criteria
- Senior-engineer review completed
- Architectural risks identified
- MVP scope is realistic
- Phase plan is approved

### Gate
**STOP. Wait for explicit approval before Phase 1.**

---

## Phase 1 — Development Environment & Foundation
**Goal:** Clean, working development environment. Backend starts, health check works, tests run.

### Milestones
1. **1.1** Repository structure initialized
2. **1.2** Python environment (uv or venv), `pyproject.toml`, dependencies locked
3. **1.3** FastAPI app factory (`main.py`, `config.py` with Pydantic Settings)
4. **1.4** Structured logging configured
5. **1.5** `GET /health` endpoint
6. **1.6** Error handling middleware (RFC 7807 error format)
7. **1.7** Basic Pytest setup + first test (health endpoint)
8. **1.8** `.env.example`, `.gitignore`, README skeleton
9. **1.9** Git initialization, first commit

### Acceptance Criteria
- `uvicorn app.main:app` starts without errors
- `GET /health` returns `200`
- OpenAPI docs load at `/docs`
- `pytest` passes
- No secrets in codebase

### Does NOT include
- Database
- Research APIs
- LLM calls

---

## Phase 2 — Database & Persistence
**Goal:** Aiven PostgreSQL connected, all tables created, session CRUD works.

### Milestones
1. **2.1** Aiven credentials configured via environment (user provides)
2. **2.2** SQLAlchemy async engine setup + connection test
3. **2.3** All ORM models defined (all 13 tables from DATABASE_SCHEMA.md)
4. **2.4** Alembic configured, initial migration written
5. **2.5** Migration runs against Aiven successfully
6. **2.6** Repository layer: ResearchSessionRepository (CRUD)
7. **2.7** `POST /api/v1/research` and `GET /api/v1/research` stubs (persist to DB, no agent yet)
8. **2.8** Database error handling
9. **2.9** DB integration tests (using test database)

### Acceptance Criteria
- `alembic upgrade head` runs successfully
- Session can be created and retrieved from Aiven
- SSL connection enforced
- Credentials not logged or committed

---

## Phase 3 — Research Source Integrations
**Goal:** 4 academic API clients, each independently tested.

### Milestones
1. **3.1** `BaseSourceClient` abstract class + `NormalizedSource` schema
2. **3.2** OpenAlex client (search + normalize)
3. **3.3** Semantic Scholar client (search + normalize)
4. **3.4** arXiv client (search + normalize)
5. **3.5** Crossref client (DOI lookup + normalize)
6. **3.6** Rate limiting + retry + timeout for each client
7. **3.7** In-process cache
8. **3.8** Mock tests for all 4 providers

### Acceptance Criteria
- Each client tested with real API calls (integration test, manual)
- Each client tested with mocked responses (unit test, CI-safe)
- Empty results, rate limits, and timeouts handled
- No metadata fabricated

---

## Phase 4 — LLM Infrastructure
**Goal:** Reliable Gemini integration with structured output validation.

### Milestones
1. **4.1** `LLMClient` class with model abstraction
2. **4.2** `generate_structured()` with Pydantic validation
3. **4.3** JSON repair layer for malformed LLM output
4. **4.4** Bounded retry with exponential backoff
5. **4.5** Token usage tracking
6. **4.6** Unit tests with mocked Gemini responses

### Acceptance Criteria
- Valid structured outputs accepted
- Invalid outputs trigger repair → revalidation → error
- Retries are bounded (never infinite)
- API key read from environment only

---

## Phase 5 — Research Planner
**Goal:** Planner node works for all major question types.

### Milestones
1. **5.1** `ResearchPlan` and `Subquestion` Pydantic schemas
2. **5.2** Planner prompt (with detailed instructions)
3. **5.3** `research_planner` node
4. **5.4** Validation and error handling
5. **5.5** Tests: comparison question, narrow question, ambiguous question, multi-part question

### Acceptance Criteria
- Plan validated on 5 different question types
- Subquestions are distinct and relevant
- Ambiguous questions handled gracefully

---

## Phase 6 — Retrieval & Source Ranking
**Goal:** Multi-source pipeline from query → deduplicated → ranked sources.

### Milestones
1. **6.1** `query_generator` node (initial queries)
2. **6.2** `search_executor` node (async fan-out)
3. **6.3** `result_normalizer` node
4. **6.4** `deduplicator` node (DOI → ID → title matching)
5. **6.5** `relevance_ranker` node (scoring)
6. **6.6** Source persistence to database
7. **6.7** Tests: deduplication, ranking, empty results

### Acceptance Criteria
- Sources from 3+ providers combined correctly
- Duplicates removed (DOI match tested explicitly)
- Ranking is explainable
- Empty results from one provider don't crash pipeline

---

## Phase 7 — Evidence Extraction
**Goal:** Structured evidence extracted from ranked source abstracts.

### Milestones
1. **7.1** `Evidence` Pydantic schema
2. **7.2** Evidence extraction prompt
3. **7.3** `evidence_extractor` node (batched, concurrent)
4. **7.4** Evidence persistence to database
5. **7.5** Tests: relevant abstract, irrelevant abstract, missing abstract

### Acceptance Criteria
- Evidence references real source IDs
- Missing fields represented as null (not invented)
- Irrelevant sources produce low relevance scores
- Extraction logged per source

---

## Phase 8 — Research Evaluation & Gap Analysis
**Goal:** Coverage evaluator + gap analyzer nodes.

### Milestones
1. **8.1** `coverage_evaluator` node
2. **8.2** Coverage threshold configuration
3. **8.3** `gap_analyzer` node (LLM: characterize gaps)
4. **8.4** `subquestion_coverage` persistence
5. **8.5** Tests: fully covered, partially covered, uncovered scenarios

### Acceptance Criteria
- Coverage score computed deterministically
- Gaps identified per subquestion
- Scores documented as heuristic

---

## Phase 9 — LangGraph Agent
**Goal:** Complete StateGraph running end-to-end with iterative loop.

### Milestones
1. **9.1** `ResearchState` TypedDict definition
2. **9.2** StateGraph with all nodes wired
3. **9.3** Conditional routing (`route_research_decision`)
4. **9.4** Iteration control (loop back to `query_generator` → `search_executor`)
5. **9.5** Stopping condition tests (max iterations, max sources, saturation)
6. **9.6** Cancellation flag check
7. **9.7** `completion_handler` node
8. **9.8** `GET /api/v1/research/{id}/progress` endpoint
9. **9.9** `POST /api/v1/research/{id}/cancel` endpoint
10. **9.10** End-to-end integration test (mocked LLM + mocked APIs)

### Acceptance Criteria
- Graph runs from start to finish
- Insufficient evidence triggers re-search
- Stopping conditions tested
- Progress endpoint returns real node state
- Failed nodes don't crash the entire graph

---

## Phase 10 — Synthesis & Contradiction Analysis
**Goal:** Claims generated from evidence; contradictions identified.

### Milestones
1. **10.1** `Claim` and `Contradiction` Pydantic schemas
2. **10.2** `evidence_synthesizer` node
3. **10.3** `contradiction_analyzer` node
4. **10.4** Evidence ID validation (no hallucinated IDs)
5. **10.5** Claims and contradictions persisted to DB
6. **10.6** Tests: consensus scenario, contradiction scenario, insufficient evidence

### Acceptance Criteria
- Every claim has ≥ 1 valid evidence ID
- Contradictions reference both evidence items
- Partial contradictions distinguished from direct contradictions

---

## Phase 11 — Citation Verification & Report Generation
**Goal:** Citation-verified, structured report generated and persisted.

### Milestones
1. **11.1** `CitationCheck` pipeline (all 6 stages)
2. **11.2** Crossref live DOI resolution (best-effort)
3. **11.3** `citation_verifier` node
4. **11.4** `ResearchReport` Pydantic schema
5. **11.5** `report_generator` node
6. **11.6** Report persistence
7. **11.7** `GET /api/v1/research/{id}/report` endpoint
8. **11.8** Tests: verified citations, unverified citations, missing sources

### Acceptance Criteria
- Every reference in the report maps to a real source record
- Citation status is honest (never claims verified unless actually verified)
- Limitations and stop reason always disclosed
- Report endpoint returns structured JSON

---

## Phase 12 — Frontend
**Goal:** All frontend pages built with mock data, polished UI.

### Milestones
1. **12.1** Next.js project init + Tailwind + TypeScript
2. **12.2** Design system (typography, spacing, color palette)
3. **12.3** Research form page
4. **12.4** Research progress page (mock)
5. **12.5** Report viewer page (mock)
6. **12.6** Evidence explorer page (mock)
7. **12.7** Source explorer page (mock)
8. **12.8** Research history page (mock)
9. **12.9** API client (`lib/api.ts`) with TypeScript types
10. **12.10** Loading states, error states, empty states for all pages
11. **12.11** Responsive layout
12. **12.12** Accessibility review

### Acceptance Criteria
- All pages render correctly on desktop and mobile
- No controls are decorative (all buttons do something)
- Mock data clearly separated from real data
- No console errors

---

## Phase 13 — Full-Stack Integration
**Goal:** Frontend connected to real backend. Real research can be submitted and tracked.

### Milestones
1. **13.1** Replace mock data with real API calls
2. **13.2** Research submission + session ID routing
3. **13.3** Progress polling (2-second interval)
4. **13.4** Report loading
5. **13.5** Sources and evidence loading
6. **13.6** Research history
7. **13.7** Cancellation UI
8. **13.8** API error handling in UI
9. **13.9** End-to-end test with real research question

### Acceptance Criteria
- Real research completes end-to-end
- Progress accurately reflects backend state
- No mock data shown as real
- API errors show user-friendly messages

---

## Phase 14 — Evaluation, Hardening & Deployment
**Goal:** Production deployment, test dataset, documented evaluation results.

### Milestones
1. **14.1** Evaluation dataset (30+ questions)
2. **14.2** Evaluation runner script
3. **14.3** Citation quality metrics measured
4. **14.4** Retrieval quality metrics measured
5. **14.5** Security review (secrets, CORS, SQL injection, prompt injection)
6. **14.6** Performance: response time under load
7. **14.7** Backend deployment (Railway / Render)
8. **14.8** Frontend deployment (Vercel)
9. **14.9** Environment configuration for production
10. **14.10** README finalized (architecture diagram, demo, setup instructions)
11. **14.11** AGENTS.md finalized
12. **14.12** GitHub repository cleaned and professional

### Acceptance Criteria
- Both frontend and backend deployed
- Real research works on deployed version
- Evaluation results measured and documented (not fabricated)
- README is portfolio-grade
- No secrets exposed anywhere

---

## Post-MVP Backlog (Future Phases)

| Feature | Effort | Value |
|---------|--------|-------|
| PDF full-text extraction | High | High |
| Vector embeddings + semantic search | High | High |
| User authentication | Medium | Medium |
| Research export (PDF/DOCX) | Medium | Medium |
| Background job queue (APScheduler) | Medium | High |
| Citation format conversion | Low | Low |
| Interactive evidence graph | High | Medium |
| Follow-up research questions | Medium | High |
| Benchmark dashboard | Medium | Medium |

These are out of scope for the MVP. Do not implement until Phase 14 is complete and approved.
