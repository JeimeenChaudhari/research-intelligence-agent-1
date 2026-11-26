# Research Intelligence Agent

> **Status:** Phase 0 — Architecture & Planning  
> Application code has not been written yet.

An autonomous AI research assistant that investigates complex research questions using multiple academic sources, extracts structured evidence, evaluates coverage, identifies contradictions, verifies citations, and generates traceable research reports.

---

## What This Is

Unlike a chatbot that returns a single answer, this system:

1. **Plans** — Decomposes your question into researchable subquestions
2. **Searches** — Queries OpenAlex, Semantic Scholar, arXiv, and Crossref
3. **Retrieves** — Normalizes, deduplicates, and ranks academic sources
4. **Extracts** — Pulls structured evidence from paper abstracts
5. **Evaluates** — Scores research coverage and iterates if gaps remain
6. **Synthesizes** — Generates evidence-grounded claims
7. **Detects** — Identifies contradictions between sources
8. **Verifies** — Validates every citation against the research dataset
9. **Reports** — Produces a structured, fully-cited research report

---

## Technology Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js · TypeScript · Tailwind CSS |
| Backend API | FastAPI · Python 3.12 · Pydantic v2 |
| AI Agent | LangGraph · Google Gemini |
| Database | Aiven PostgreSQL · SQLAlchemy 2.x · Alembic |
| Research Sources | OpenAlex · Semantic Scholar · arXiv · Crossref |

---

## Project Architecture

```
research-intelligence-agent/
├── frontend/          # Next.js research workspace (Phase 12+)
├── backend/           # FastAPI + LangGraph agent (Phase 1+)
├── docs/              # Architecture documentation
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── API.md
│   ├── AGENT_WORKFLOW.md
│   ├── ROADMAP.md
│   ├── EVALUATION_PLAN.md
│   └── SECURITY.md
├── evals/             # Evaluation dataset and runner
├── AGENTS.md          # Agent context guide
└── PROJECT_STATUS.md  # Current progress
```

---

## Documentation

| Document | Description |
|----------|-------------|
| [PRD](docs/PRD.md) | Product requirements and user stories |
| [Architecture](docs/ARCHITECTURE.md) | System design, ADRs, component design |
| [Database Schema](docs/DATABASE_SCHEMA.md) | PostgreSQL schema (13 tables) |
| [API Design](docs/API.md) | REST endpoints and schemas |
| [Agent Workflow](docs/AGENT_WORKFLOW.md) | LangGraph StateGraph design |
| [Roadmap](docs/ROADMAP.md) | 14-phase development plan |
| [Evaluation Plan](docs/EVALUATION_PLAN.md) | Test dataset and quality metrics |
| [Security](docs/SECURITY.md) | Threat model and mitigations |
| [Project Status](PROJECT_STATUS.md) | Current implementation status |

---

## Development Setup

> Setup instructions will be written in Phase 1.

**Prerequisites (planned):**
- Python 3.12+
- Node.js 20+
- Aiven PostgreSQL (provisioned separately)
- Google Gemini API key

---

## Development Phases

| Phase | Description |
|-------|-------------|
| ✅ **0** | Planning & Architecture |
| 1 | Development Environment & Foundation |
| 2 | Database & Persistence |
| 3 | Research Source Integrations |
| 4 | LLM Infrastructure |
| 5 | Research Planner |
| 6 | Retrieval & Source Ranking |
| 7 | Evidence Extraction |
| 8 | Research Evaluation & Gap Analysis |
| 9 | LangGraph Agent |
| 10 | Synthesis & Contradiction Analysis |
| 11 | Citation Verification & Report Generation |
| 12 | Frontend |
| 13 | Full-Stack Integration |
| 14 | Evaluation, Hardening & Deployment |

---

## Limitations (MVP)

- Evidence is extracted from paper **abstracts only** — not full text
- No user authentication (single-user demo mode)
- No PDF processing
- Research budget is bounded (3 iterations, 50 max sources by default)
- Background job reliability is limited to FastAPI BackgroundTasks (no Redis queue)

---

## Author

Built as a portfolio project demonstrating:
- Agentic AI system design (LangGraph)
- LLM reliability engineering (structured outputs, Pydantic validation)
- Backend engineering (FastAPI, async Python)
- Research automation (multi-source academic API integration)
- Full-stack delivery (Next.js + TypeScript)
- ML/AI evaluation methodology
