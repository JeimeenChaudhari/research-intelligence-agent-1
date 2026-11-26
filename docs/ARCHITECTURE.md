# Architecture Document
# Research Intelligence Agent

**Version:** 0.1 — Phase 0  
**Date:** 2026-11-26  
**Status:** Draft — Awaiting Approval

---

## 1. Architecture Overview

The Research Intelligence Agent uses a **modular monolith** architecture. All backend logic runs within a single Python process. There are no separate microservices. Complexity is managed through internal module boundaries, not deployment boundaries.

```
┌──────────────────────────────────────────────────────────────────────┐
│  User Browser                                                        │
│  Next.js / TypeScript / Tailwind CSS                                 │
│  Vercel                                                              │
└────────────────────────────┬─────────────────────────────────────────┘
                             │ HTTPS REST (JSON)
                             ▼
┌──────────────────────────────────────────────────────────────────────┐
│  Backend API Layer                                                   │
│  FastAPI / Python 3.12 / Pydantic v2                                 │
│  Railway / Render                                                    │
│                                                                      │
│  ┌────────────┐  ┌─────────────┐  ┌──────────────┐                  │
│  │  REST API  │  │  Schemas    │  │  Services    │                  │
│  │  Routers   │  │  (Pydantic) │  │  Layer       │                  │
│  └────────────┘  └─────────────┘  └──────────────┘                  │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────┐        │
│  │  Research Agent (LangGraph StateGraph)                   │        │
│  │                                                          │        │
│  │  Planner → QueryGen → Search → Normalize → Dedup →      │        │
│  │  Rank → Extract → Evaluate → [Gap Loop] → Synthesize →  │        │
│  │  Contradict → Verify → Report → Persist                 │        │
│  └──────────────────────────────────────────────────────────┘        │
│                                                                      │
│  ┌────────────┐  ┌─────────────────────────────────────────┐         │
│  │  LLM Layer │  │  Source Integrations                    │         │
│  │  Gemini    │  │  OpenAlex │ Semantic Scholar │ arXiv    │         │
│  │  Abstracted│  │  Crossref                               │         │
│  └────────────┘  └─────────────────────────────────────────┘         │
│                                                                      │
│  ┌──────────────────────────────────────────────────────────┐        │
│  │  Repository Layer                                        │        │
│  │  SQLAlchemy 2.x (async) / Alembic                       │        │
│  └──────────────────────────────────────────────────────────┘        │
└────────────────────────────┬─────────────────────────────────────────┘
                             │ SSL / asyncpg
                             ▼
┌──────────────────────────────────────────────────────────────────────┐
│  Aiven PostgreSQL (Managed)                                          │
│  Persistent research sessions, sources, evidence, reports            │
└──────────────────────────────────────────────────────────────────────┘
                             │
         ┌───────────────────┼──────────────────────┐
         ▼                   ▼                       ▼
   OpenAlex API    Semantic Scholar API         arXiv API
   (free)          (unauthenticated tier)       (free)
                                           Crossref API (free)
```

---

## 2. Backend Internal Architecture

### 2.1 Layer Responsibilities

```
backend/app/
│
├── api/           ← FastAPI routers. Input validation, HTTP semantics only.
│                    No business logic here.
│
├── schemas/       ← Pydantic v2 models for API requests and responses.
│                    Shared across API and internal layers.
│
├── models/        ← SQLAlchemy ORM models (database table definitions).
│
├── repositories/  ← Database access layer. All SQL lives here.
│                    Returns domain objects, not raw ORM rows.
│
├── services/      ← Business logic orchestration.
│                    Calls repositories and coordinates components.
│                    Does NOT contain SQL or HTTP calls directly.
│
├── research/      ← LangGraph agent. The autonomous research engine.
│   ├── state.py      TypedDict state schema for the graph.
│   ├── graph.py      StateGraph definition and node wiring.
│   ├── workflow.py   Entry point for triggering research runs.
│   ├── routing.py    Conditional edge logic (should_continue_research, etc.)
│   └── nodes/        One file per graph node.
│
├── sources/       ← Academic API integrations.
│   ├── base.py       Abstract base class (interface contract).
│   ├── openalex.py
│   ├── semantic_scholar.py
│   ├── arxiv.py
│   └── crossref.py
│
├── extraction/    ← LLM-based evidence extraction logic.
├── evaluation/    ← Coverage scoring, gap detection.
├── synthesis/     ← Claim generation, consensus analysis.
├── citations/     ← Citation format and metadata verification.
├── reports/       ← Report assembly and formatting.
├── retrieval/     ← Deduplication, normalization, ranking.
├── observability/ ← Structured logging, execution tracking.
├── database/      ← SQLAlchemy engine setup, session management.
├── config.py      ← Pydantic Settings (environment variables).
└── main.py        ← FastAPI application factory.
```

### 2.2 Key Design Principles

**Separation of concerns per layer**
- Routers only validate HTTP input and return HTTP responses.
- Services orchestrate but don't touch SQL or HTTP directly.
- Repositories own all SQL.
- Nodes own all agent logic for their specific step.

**LLM calls are isolated and validated**
- All LLM calls go through the abstraction in `services/llm.py`.
- All LLM outputs are parsed with Pydantic before use.
- If validation fails, structured repair is attempted, then the error is raised with full context.

**Sources are interchangeable**
- Every source implements `BaseSourceClient`.
- The agent calls sources through the interface, not concrete classes.
- Adding a new source means adding one file and registering it.

**Determinism first**
- Deduplication, normalization, scoring, stopping conditions: deterministic Python code.
- LLM used only where natural language understanding is genuinely required.

---

## 3. Research Agent Architecture (LangGraph)

### 3.1 State Graph Overview

```
                    ┌─────────────────────┐
                    │   START             │
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  research_planner   │  LLM: generate plan + subquestions
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  query_generator    │  LLM: generate search query variations
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  search_executor    │  Async: call all source APIs
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  result_normalizer  │  Deterministic: normalize + validate
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  deduplicator       │  Deterministic: DOI → ID → title match
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  relevance_ranker   │  Deterministic: score + rank
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  evidence_extractor │  LLM: structured extraction per source
                    └──────────┬──────────┘
                               │
                    ┌──────────▼──────────┐
                    │  coverage_evaluator │  Deterministic: subquestion coverage
                    └──────────┬──────────┘
                               │
              ┌────────────────┴────────────────┐
              │  route_research_decision()       │
              │  Conditional edge               │
              └────────┬────────────────────────┘
                       │                        │
        INSUFFICIENT   │                        │  SUFFICIENT (or limit reached)
                       │                        │
            ┌──────────▼──────────┐             │
            │  gap_analyzer       │             │
            └──────────┬──────────┘             │
                       │                        │
            ┌──────────▼──────────┐             │
            │  query_generator    │  (re-enter) │
            │  (gap-targeted)     │             │
            └──────────┬──────────┘             │
                       │                        │
            [back to search_executor]           │
                                                │
                               ┌────────────────▼────────────────┐
                               │  evidence_synthesizer           │  LLM
                               └────────────────┬────────────────┘
                                                │
                               ┌────────────────▼────────────────┐
                               │  contradiction_analyzer         │  LLM
                               └────────────────┬────────────────┘
                                                │
                               ┌────────────────▼────────────────┐
                               │  citation_verifier              │  Deterministic + API
                               └────────────────┬────────────────┘
                                                │
                               ┌────────────────▼────────────────┐
                               │  report_generator               │  LLM
                               └────────────────┬────────────────┘
                                                │
                               ┌────────────────▼────────────────┐
                               │  completion_handler             │  Persist to DB
                               └────────────────┬────────────────┘
                                                │
                                            ┌───▼───┐
                                            │  END  │
                                            └───────┘
```

### 3.2 Stopping Condition Decision Logic

The `route_research_decision` conditional edge evaluates:

```python
def route_research_decision(state: ResearchState) -> str:
    if state["iteration_count"] >= state["max_iterations"]:
        return "synthesize"  # hard stop
    if state["total_sources"] >= state["max_sources"]:
        return "synthesize"  # hard stop
    if state["consecutive_empty_iterations"] >= 2:
        return "synthesize"  # search saturation
    if state["coverage_score"] >= COVERAGE_THRESHOLD:
        return "synthesize"  # sufficient
    if state["is_cancelled"]:
        return "completion_handler"  # user cancellation
    return "gap_analyzer"  # continue research
```

### 3.3 Node Responsibilities Summary

| Node | Type | Responsibility |
|------|------|---------------|
| `research_planner` | LLM | Parse question → structured plan + subquestions |
| `query_generator` | LLM | Generate search query variations per subquestion |
| `search_executor` | I/O | Async fan-out to all source APIs |
| `result_normalizer` | Deterministic | Normalize all results to `NormalizedSource` schema |
| `deduplicator` | Deterministic | Remove duplicates, merge provider records |
| `relevance_ranker` | Deterministic | Score and rank sources |
| `evidence_extractor` | LLM | Extract `Evidence` structs from abstracts |
| `coverage_evaluator` | Deterministic | Score subquestion coverage, identify gaps |
| `gap_analyzer` | LLM | Characterize gaps → new query targets |
| `evidence_synthesizer` | LLM | Generate `Claim` structs linked to evidence |
| `contradiction_analyzer` | LLM | Identify and explain contradictions |
| `citation_verifier` | Deterministic + I/O | Validate every citation against dataset + Crossref |
| `report_generator` | LLM | Assemble final structured report |
| `completion_handler` | Deterministic | Persist report, update session status |

---

## 4. Source Integration Architecture

### 4.1 Base Interface

```python
class BaseSourceClient(ABC):
    @abstractmethod
    async def search(self, query: str, filters: SearchFilters) -> list[RawResult]: ...
    
    @abstractmethod
    async def get_paper(self, provider_id: str) -> RawResult | None: ...
    
    @abstractmethod
    def normalize(self, raw: RawResult) -> NormalizedSource: ...
    
    @property
    @abstractmethod
    def provider_name(self) -> str: ...
```

### 4.2 Source-Specific Notes

| Source | Base URL | Auth | Rate Limit | Key Fields |
|--------|----------|------|-----------|------------|
| OpenAlex | api.openalex.org | None required (email polite pool recommended) | 10 req/s polite pool | DOI, abstract, citations, venue |
| Semantic Scholar | api.semanticscholar.org | Optional API key | 1 req/s unauth, 100/s with key | paperId, abstract, citations, tldr |
| arXiv | export.arxiv.org | None | 3 req/s | arXiv ID, abstract, categories |
| Crossref | api.crossref.org | None (mailto polite pool) | Generous | DOI metadata verification |

### 4.3 Caching Strategy (MVP)
- In-process dict cache keyed by (provider, query_hash).
- TTL: 1 hour per process lifetime (not persisted across restarts).
- Purpose: avoid re-querying same search within a research run's iterative loop.
- Not a distributed cache. No Redis needed.

---

## 5. Data Flow

```
User Question
    │
    ▼
[FastAPI] POST /api/v1/research
    │  Validate input
    │  Create ResearchSession in DB (status=PENDING)
    │  Trigger background task
    │
    ▼
[Background Task] run_research_workflow(session_id)
    │  Update status → RUNNING
    │  Build initial ResearchState
    │  Compile and invoke LangGraph
    │
    ▼
[LangGraph] Execute workflow nodes
    │  Each node reads/writes ResearchState
    │  Key state mutations persisted incrementally to DB
    │  (plan, sources, evidence saved as they are created)
    │
    ▼
[completion_handler] 
    │  Persist final report
    │  Update session status → COMPLETED
    │
    ▼
[FastAPI] GET /api/v1/research/{session_id}/report
    │  Return persisted report
```

---

## 6. Research Session Reliability Strategy

### MVP Strategy: FastAPI BackgroundTasks + DB Polling

**Chosen approach:**
- Research runs in a FastAPI `BackgroundTask` (same process, separate thread/coroutine).
- State is persisted incrementally to the database.
- On application restart, a startup handler queries for sessions in `RUNNING` status and marks them `INTERRUPTED`.
- Users see `INTERRUPTED` status and can choose to re-submit.

**Limitations (must be documented):**
- If the process crashes mid-research, in-progress work is lost (not checkpointed per-step).
- Only one research run can safely run at a time per process instance.
- No retry of interrupted tasks (user must re-submit).

**Mitigations:**
- LangGraph checkpointing via `MemorySaver` will snapshot state at node boundaries during the run.
- If the graph completes a node before crash, re-running from scratch is safe (idempotent at the session level via `session_id`).
- Future: Redis + Celery or APScheduler for true background jobs (explicitly deferred).

---

## 7. LLM Architecture

### 7.1 Model Abstraction

```python
class LLMClient:
    def __init__(self, model: str, temperature: float): ...
    
    async def generate_structured(
        self, 
        prompt: str, 
        response_schema: type[BaseModel],
        max_retries: int = 3
    ) -> BaseModel: ...
    
    async def generate_text(self, prompt: str) -> str: ...
```

All agent nodes call `LLMClient`, never `genai` directly. This enables:
- Model swapping without touching node logic
- Centralized retry and validation logic
- Token usage tracking

### 7.2 Structured Output Pipeline

```
LLMClient.generate_structured(prompt, schema)
    │
    ├─► Call Gemini with response_mime_type="application/json"
    │
    ├─► Parse JSON response
    │
    ├─► Validate with Pydantic schema
    │
    ├─► If ValidationError → attempt JSON repair (json_repair library)
    │
    ├─► Re-validate after repair
    │
    └─► If still invalid → raise LLMOutputError (node handles)
```

### 7.3 Models Used

| Task | Model | Reason |
|------|-------|--------|
| Research planning | gemini-2.0-flash | Fast, good at structured JSON |
| Query generation | gemini-2.0-flash | Simple, structured |
| Evidence extraction | gemini-2.0-flash | Per-source, high volume |
| Synthesis | gemini-2.5-pro (optional) | Complex reasoning |
| Contradiction analysis | gemini-2.5-pro (optional) | Nuanced |
| Report generation | gemini-2.5-pro (optional) | Long-form quality |

**Default MVP: gemini-2.0-flash for all nodes** (cost-effective, quota-friendly).  
Model selection is configurable per node via `config.py`.

---

## 8. Frontend Architecture

### 8.1 Page Structure

```
app/
├── page.tsx                  ← Landing / Research workspace
├── research/
│   └── [sessionId]/
│       ├── page.tsx          ← Research progress view
│       ├── report/
│       │   └── page.tsx      ← Final report viewer
│       ├── evidence/
│       │   └── page.tsx      ← Evidence explorer
│       └── sources/
│           └── page.tsx      ← Source explorer
└── history/
    └── page.tsx              ← Research history list
```

### 8.2 State Management
- React Server Components for initial data loading.
- Client components for interactive elements.
- `useQuery` (TanStack Query) for polling and data fetching.
- No global state manager needed for MVP.
- Local component state for UI controls.

### 8.3 API Client
- Single typed API client in `lib/api.ts`.
- All types imported from `types/api.ts` (mirrors backend Pydantic schemas).
- Polling interval: 2 seconds during active research.

---

## 9. Security Architecture

### 9.1 Secret Management
- All secrets via environment variables.
- `.env` never committed (`.env.example` committed).
- Backend reads secrets via Pydantic `Settings` class on startup.
- Startup fails if required secrets are missing.

### 9.2 Input Validation
- All API inputs validated with Pydantic.
- Research question sanitized before LLM use.
- Source content (abstracts) treated as untrusted — never inserted into system prompt without escaping.
- Prompt injection risk mitigated by using structured output mode.

### 9.3 Database Security
- Aiven PostgreSQL over SSL (required, enforced).
- SQLAlchemy parameterized queries only (no raw SQL string concatenation).
- Connection string from environment variable only.

### 9.4 CORS
- Explicit CORS origins in config (not wildcard `*` in production).

---

## 10. Architecture Decision Records

### ADR-001: Modular Monolith over Microservices
**Decision:** Single FastAPI application.  
**Reason:** MVP complexity does not justify deployment and operational overhead of microservices. Module boundaries provide sufficient separation.  
**Consequence:** Horizontal scaling requires process-level coordination in future (acceptable post-MVP).

### ADR-002: LangGraph for Agent Orchestration
**Decision:** Use LangGraph `StateGraph`.  
**Reason:** Provides typed state, conditional routing, node isolation, and optional checkpointing. Fits the iterative research workflow cleanly.  
**Consequence:** LangGraph version must be pinned; API surface has changed between versions.

### ADR-003: Gemini as Primary LLM
**Decision:** Google Gemini (gemini-2.0-flash default).  
**Reason:** Specified in project requirements. Competitive performance, structured output support, generous free tier.  
**Consequence:** Model abstraction layer ensures future model swaps require minimal changes.

### ADR-004: PostgreSQL Only (No Redis)
**Decision:** No Redis, Celery, or external queue for MVP.  
**Reason:** Research runs are single-user, session duration is bounded (≤10 min), and DB-based status tracking is sufficient.  
**Consequence:** True background job durability is limited. Documented as known limitation.

### ADR-005: Polling over WebSockets for Progress
**Decision:** Frontend polls GET /progress every 2 seconds.  
**Reason:** Polling is universally supported, simpler to implement, and adequate for ≤10 min research sessions.  
**Consequence:** 2-second update lag. No server push overhead.

### ADR-006: Abstract-Only Research (No PDF)
**Decision:** MVP uses paper abstracts only.  
**Reason:** Keeps implementation feasible. PDF parsing adds significant complexity.  
**Consequence:** Evidence is based on abstracts. This limitation is disclosed prominently in all reports.

### ADR-007: In-Process Cache (No Redis)
**Decision:** Use in-process dict for query result caching.  
**Reason:** No Redis in MVP. Cache only needed within a research run's iteration loop.  
**Consequence:** Cache does not persist across runs or server restarts. Acceptable for MVP.
