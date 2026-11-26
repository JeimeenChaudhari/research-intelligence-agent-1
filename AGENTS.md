# AGENTS.md
# Research Intelligence Agent

This file provides context for AI agents (including Antigravity) and human contributors working on this codebase.

---

## Project Summary

An autonomous AI research assistant that:
1. Takes a complex research question
2. Plans research strategy and subquestions
3. Searches multiple academic APIs (OpenAlex, Semantic Scholar, arXiv, Crossref)
4. Extracts structured evidence from abstracts
5. Evaluates coverage and iterates if gaps remain
6. Synthesizes evidence, detects contradictions, verifies citations
7. Generates a traceable, cited research report

**Tech stack:** Next.js + TypeScript (frontend) · FastAPI + Python 3.12 (backend) · LangGraph + Gemini (agent) · Aiven PostgreSQL (persistence)

---

## Current Status

**Phase 2 — DATABASE & PERSISTENCE (COMPLETE — AWAITING APPROVAL)**

All 13 ORM models, async Alembic migration (`0001_initial_schema` applied to Aiven PostgreSQL over SSL), `ResearchSessionRepository`, startup interruption recovery, live DB health check (`"database": "connected"`), and Research Session API stubs are implemented and verified with 31 passing pytest tests (93.08% coverage).  
**Do not start Phase 3 until Phase 2 is approved by the user.**

---

## Repository Structure

```
research-intelligence-agent/
├── frontend/              # Next.js app (Phase 12+)
├── backend/               # FastAPI + LangGraph (Phase 1+)
├── docs/                  # Architecture and design documents
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── API.md
│   ├── AGENT_WORKFLOW.md
│   ├── ROADMAP.md
│   ├── EVALUATION_PLAN.md
│   └── SECURITY.md
├── evals/                 # Evaluation dataset and runner (Phase 14)
├── AGENTS.md              # This file
├── PROJECT_STATUS.md      # Current implementation status
├── README.md
├── .env.example
└── .gitignore
```

---

## Development Rules (Mandatory)

1. **One phase at a time.** Never implement Phase N+1 until Phase N is approved.
2. **Plan before coding.** Read existing code, propose steps, wait for approval.
3. **No secrets in code.** All API keys and credentials via environment variables only.
4. **LLM outputs are validated.** Every LLM call uses Pydantic validation; never use raw LLM output directly.
5. **Determinism first.** Routing, deduplication, stopping conditions: Python code, not LLM decisions.
6. **Never fabricate.** No invented sources, DOIs, test results, or evaluation metrics.
7. **Test after implementation.** Tests are run and results reported, not assumed.
8. **Document changes.** Update PROJECT_STATUS.md and affected docs after each milestone.

---

## Key Architecture Decisions

| Decision | Choice | Reason |
|----------|--------|--------|
| Agent framework | LangGraph StateGraph | Typed state, conditional routing, iterative workflow support |
| LLM | Gemini 2.0 Flash (default) | Structured output support, adequate quota, specified in requirements |
| Database | Aiven PostgreSQL | Specified in requirements |
| Background jobs | FastAPI BackgroundTasks (MVP) | No Redis in MVP; acceptable for single-user demo |
| Progress updates | Polling (2s interval) | Simpler than WebSocket; adequate for ≤10 min runs |
| PDF extraction | Deferred | Out of MVP scope |

---

## LLM Usage Rules

LLMs are used ONLY for:
- Research planning (planner node)
- Query generation (query_generator node)
- Evidence extraction (evidence_extractor node)
- Gap characterization (gap_analyzer node)
- Evidence synthesis (evidence_synthesizer node)
- Contradiction interpretation (contradiction_analyzer node)
- Report writing (report_generator node)

LLMs are NEVER used for:
- Deciding whether to continue the research loop (deterministic code)
- Deduplication
- Relevance score computation
- Citation format checking
- Database operations
- State transitions

---

## Source Integration Contracts

Every source client must implement `BaseSourceClient`:
- `async search(query, filters) -> list[RawResult]`
- `async get_paper(provider_id) -> RawResult | None`
- `normalize(raw) -> NormalizedSource`
- `provider_name: str`

---

## Critical Non-Negotiables

- Never store secrets in code
- Never fabricate sources or citations
- Never claim a test passed without running it
- Never claim an API integration works without testing it
- Never show mock data as real research results
- Always disclose when research stops due to limits rather than coverage
- Always disclose that evidence is abstract-only
