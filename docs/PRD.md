# Product Requirements Document (PRD)
# Research Intelligence Agent

**Version:** 0.1 — Phase 0  
**Date:** 2026-11-26  
**Status:** Draft — Awaiting Approval

---

## 1. Product Overview

### 1.1 Product Name
Research Intelligence Agent

### 1.2 Product Summary
An autonomous AI research assistant that investigates complex research questions using multiple academic sources, extracts structured evidence, evaluates coverage, identifies contradictions, verifies citations, and generates traceable research reports — without human intervention between steps.

### 1.3 Problem Statement
Existing tools for academic research either:
- Return raw search results with no synthesis (Google Scholar, Semantic Scholar UI)
- Generate hallucinated summaries with no source traceability (generic LLM chat)
- Require heavy manual effort to aggregate, deduplicate, and compare evidence across sources

No existing accessible tool provides: multi-source retrieval → structured evidence extraction → iterative gap-filling → contradiction detection → citation-verified report generation, as a single traceable autonomous workflow.

### 1.4 Target User
AI Engineering portfolio audience: recruiters, hiring managers, and senior engineers evaluating:
- Agentic system design skills
- LLM reliability and structured output engineering
- Backend engineering quality
- Full-stack delivery

Secondary: Computer Engineering researchers and students who need automated literature reviews.

---

## 2. MVP Product Requirements

### 2.1 Functional Requirements

#### FR-01: Research Question Submission
- User submits a free-text research question via the frontend.
- Optional parameters: research depth (standard / thorough), date range filter.
- System validates the input (non-empty, reasonable length ≤ 2000 characters).
- System creates a research session and returns a session ID.

#### FR-02: Research Planning
- System generates a structured research plan from the question.
- Plan includes: main question, research objectives, scope, subquestions, comparison dimensions, search keywords, query variations, required evidence types, and suggested source types.
- Plan is persisted and viewable by the user.

#### FR-03: Multi-Source Academic Search
- System searches OpenAlex, Semantic Scholar, arXiv, and Crossref.
- Each provider is queried with generated query variations.
- Results are retrieved asynchronously where possible.
- API errors from any provider do not stop the entire research run.

#### FR-04: Source Normalization and Deduplication
- All sources are normalized to a shared schema.
- Deduplication uses DOI → provider ID → title normalization priority.
- Provenance (which provider discovered the source) is preserved.
- Deduplication is deterministic.

#### FR-05: Relevance Ranking
- Deduplicated sources are ranked by relevance to the research question and subquestions.
- Ranking factors: query relevance, recency, metadata completeness, citation count (when available).
- Ranking is explainable (scores and factors are stored).

#### FR-06: Evidence Extraction
- System extracts structured evidence from each relevant source's abstract.
- Evidence schema: objective, methodology, dataset/setting, key findings, limitations, supporting passage, relevance explanation.
- Extraction uses Gemini structured output with Pydantic validation.
- Sources with irrelevant or missing abstracts are handled gracefully.

#### FR-07: Research Coverage Evaluation
- System evaluates whether retrieved evidence adequately covers each subquestion.
- Gaps are identified per subquestion.
- Coverage score is computed as a heuristic (not presented as scientific).

#### FR-08: Iterative Research
- When coverage is insufficient, system generates additional queries targeting gaps.
- Previously searched queries are tracked to avoid redundancy.
- System searches again, deduplicates, extracts, and re-evaluates.

#### FR-09: Stopping Conditions
All of the following are enforced:
- Maximum iterations reached (default: 3)
- Maximum unique sources collected (default: 50)
- Maximum API calls per provider (configurable)
- Execution timeout (default: 10 minutes)
- Coverage threshold met
- No new sources in last iteration
- User cancellation

#### FR-10: Evidence Synthesis
- System synthesizes evidence across sources to generate claims.
- Claims are linked to source evidence with IDs.
- Consensus findings and disputed findings are separated.

#### FR-11: Contradiction Detection
- System identifies contradictory findings between sources.
- Contradictions record: source A, source B, claim, explanation.
- Potential reasons for disagreement are noted (methodology, dataset, metric differences).

#### FR-12: Citation Verification
- Every source reference in the report is validated against the research dataset.
- DOI format is validated.
- Metadata consistency is checked (title, authors, year).
- Citation status: Verified / Partially Supported / Unverified / Unsupported / Invalid.

#### FR-13: Report Generation
- System generates a structured report with sections defined in Section 21 of MASTER INSTRUCTION.
- All claims reference evidence IDs.
- Report is persisted to the database.

#### FR-14: Research Session Persistence
- All sessions, plans, sources, evidence, claims, and reports are persisted to Aiven PostgreSQL.
- Session status is tracked: pending → running → completed / failed / cancelled.
- Interrupted sessions are detected on application restart.

#### FR-15: Frontend Workspace
- Research form, progress view, report view, evidence explorer, source explorer, research history.
- Progress reflects actual backend state (polling or SSE).
- No fake data shown as real research.

### 2.2 Non-Functional Requirements

| ID | Requirement | Target |
|----|-------------|--------|
| NFR-01 | Research completion (standard depth, good API responses) | ≤ 10 minutes |
| NFR-02 | API response time for status/report endpoints | ≤ 500 ms |
| NFR-03 | No single API provider failure blocks the entire run | Mandatory |
| NFR-04 | No secrets in codebase or logs | Mandatory |
| NFR-05 | All Pydantic models validated before database writes | Mandatory |
| NFR-06 | All LLM outputs validated before use | Mandatory |
| NFR-07 | Deduplication is deterministic | Mandatory |
| NFR-08 | Frontend is responsive (mobile/desktop) | Mandatory |
| NFR-09 | Frontend is accessible (WCAG 2.1 AA where practical) | Recommended |
| NFR-10 | All endpoints have tests | Mandatory |

### 2.3 Out of Scope for MVP
- PDF full-text extraction
- Vector embeddings / semantic search
- User authentication / accounts
- Shared workspaces
- Export to PDF / DOCX
- Citation format conversion (APA, IEEE)
- Background queue infrastructure (Redis, Celery)
- Real-time web research sources
- Interactive evidence graph

---

## 3. User Stories

### Core Research Flow
- **US-01:** As a user, I can submit a research question and receive a session ID.
- **US-02:** As a user, I can view the research plan generated for my question.
- **US-03:** As a user, I can track the research progress in real time.
- **US-04:** As a user, I can read the final research report with cited findings.
- **US-05:** As a user, I can inspect individual sources and their metadata.
- **US-06:** As a user, I can explore the evidence extracted from each source.
- **US-07:** As a user, I can view detected contradictions between sources.
- **US-08:** As a user, I can view citation verification results.
- **US-09:** As a user, I can view research history and reopen past sessions.
- **US-10:** As a user, I can cancel an in-progress research session.

### Reliability
- **US-11:** As a user, if the system restarts while my research is running, the session is marked appropriately and I am not left with a permanently stuck status.

---

## 4. Constraints & Assumptions

### Constraints
- Aiven PostgreSQL is the only permitted database.
- No Redis, Kafka, or Kubernetes in MVP.
- No PDF processing in MVP.
- No user authentication in MVP (single-user mode is acceptable).
- All academic API calls must respect rate limits.
- LLMs are not the source of truth for factual claims.
- All citation verification is against the research dataset, not live DOI resolution (live resolution is a bonus).

### Assumptions
- Aiven PostgreSQL is provisioned and credentials are provided by the user before Phase 2.
- Gemini API key is provided and has adequate quota.
- OpenAlex, Semantic Scholar, and arXiv are freely accessible (no paid tier required).
- Crossref is freely accessible.
- The application runs as a single-instance MVP (no horizontal scaling).

### Known Risks

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Gemini API quota exhaustion during heavy testing | Medium | High | Token tracking, budget limits, mock LLM for unit tests |
| Academic APIs returning empty results for niche queries | High | Medium | Graceful empty-result handling, disclosure in report |
| LLM structured output failures (invalid JSON) | Medium | Medium | JSON repair layer, bounded retries, validation |
| Long research runs timing out in hosted environments | Medium | High | Configurable timeouts, checkpoint persistence |
| Aiven SSL connection misconfiguration | Low | High | Environment validation on startup |
| Deduplication false positives (different papers, similar titles) | Medium | Low | Multi-field matching, prefer DOI |
| Rate limiting from Semantic Scholar (unauthenticated) | High | Medium | Backoff, caching, API key support |

---

## 5. Success Metrics (MVP)

| Metric | Target |
|--------|--------|
| End-to-end research run completes without error | ≥ 90% of test questions |
| Sources retrieved per standard query | ≥ 15 unique papers |
| Subquestion coverage after iterative research | ≥ 70% of subquestions have ≥ 1 evidence item |
| Citation verification: sources in report exist in dataset | 100% |
| No fabricated sources in any report | 100% |
| All API tests pass | 100% |
| All unit tests pass | 100% |

---

## 6. Open Questions Requiring User Decision

| # | Question | Default Assumption |
|---|----------|-------------------|
| Q-01 | Should the MVP support user-initiated cancellation of running research? | Yes, via POST /cancel endpoint and status polling |
| Q-02 | Should the app run in single-user mode (no auth) for MVP? | Yes |
| Q-03 | What is the maximum research depth (iterations) for MVP? | 3 iterations, 50 max sources |
| Q-04 | Should the frontend poll for progress or use SSE/WebSocket? | Polling (simpler, works everywhere) |
| Q-05 | Semantic Scholar API key — do you have one? | Assumed not; will use unauthenticated tier with backoff |
| Q-06 | Should we implement live DOI resolution via Crossref as part of citation verification? | Yes, as a best-effort check with timeout |
| Q-07 | Deployment: Railway or Render for backend? | Decision deferred to Phase 14 |
