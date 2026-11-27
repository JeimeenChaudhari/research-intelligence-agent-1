# Research Intelligence Agent

An autonomous, evidence-based academic research assistant built with **Next.js**, **TypeScript**, **FastAPI**, **LangGraph**, **Google Gemini**, and **Aiven PostgreSQL**.

Unlike a single-turn chatbot, the system plans subquestions, searches four academic databases, deduplicates and ranks sources, extracts structured evidence from abstracts, evaluates coverage iteratively, detects contradictions, verifies citations against the retrieved dataset and Crossref, and generates a traceable research report.

---

## Architecture

```
Next.js (Vercel) ──HTTPS REST──▶ FastAPI + LangGraph (Railway) ──SSL──▶ Aiven PostgreSQL
                                        │
        ┌───────────────┬───────────────┼───────────────┐
        ▼               ▼               ▼               ▼
    OpenAlex     Semantic Scholar     arXiv          Crossref
```

### LangGraph Workflow
`research_planner` → `query_generator` → `search_executor` → `deduplicate_and_rank` → `evidence_extractor` → `coverage_evaluator` → *(conditional: `gap_analyzer` → `query_generator` or `synthesize`)* → `citation_verifier` → `report_generator` → `completion_handler`

Routing and stopping conditions (`max_iterations`, `max_sources`, `search_saturation`, `coverage_threshold`, `timeout_seconds`, `user_cancelled`) are deterministic Python code—never delegated to the LLM.

---

## Local Development Setup

### Prerequisites
- Python 3.13+ & [`uv`](https://docs.astral.sh/uv/)
- Node.js 22+ & `npm`
- Aiven PostgreSQL service URI (SSL required)
- Google Gemini API key

### 1. Configure Environment
```bash
cp .env.example .env
# Fill in GEMINI_API_KEY and DATABASE_URL
```

### 2. Backend (FastAPI + Alembic)
```bash
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```
Health check: `http://localhost:8000/health` · Swagger UI (dev only): `http://localhost:8000/docs`

### 3. Frontend (Next.js)
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

---

## Testing & Evaluation

### Backend Tests & Linting
```bash
cd backend
uv run ruff check app/ tests/ migrations/
uv run pytest tests/ -v --cov=app
```

### Frontend Lint & Production Build
```bash
cd frontend
npm run lint
npm run build
```

### Evaluation Dataset & Runner
```bash
cd backend
uv run python ../evals/runner/run_evals.py --mode validate
# Live run against real Gemini + academic APIs (consumes API quota):
uv run python ../evals/runner/run_evals.py --mode live --limit 5
```

---

## Deployment (Railway + Vercel)

1. **Database (Aiven PostgreSQL):** Provision PostgreSQL with SSL required.
2. **Backend (Railway):** Deploy `backend/` using [backend/Dockerfile](backend/Dockerfile) and [backend/railway.json](backend/railway.json). Set `ENVIRONMENT=production`, `DATABASE_URL`, `GEMINI_API_KEY`, and `ALLOWED_ORIGINS=https://your-app.vercel.app`.
3. **Frontend (Vercel):** Deploy `frontend/` with root directory `frontend` and set `NEXT_PUBLIC_API_BASE_URL=https://your-backend.up.railway.app`.

---

## Known Limitations (MVP)

- **Abstract-only extraction:** Full-text PDFs are not parsed in the MVP; all reports disclose this limitation.
- **Single-user MVP:** No user authentication or multi-tenant workspace isolation.
- **Background execution:** Uses FastAPI `BackgroundTasks` with PostgreSQL status tracking and startup interruption detection (`running` → `interrupted`) rather than a distributed queue.
- **Heuristic scores:** Relevance and coverage scores are deterministic heuristics, not scientific confidence metrics.
