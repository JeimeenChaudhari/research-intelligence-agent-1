# API Design Document
# Research Intelligence Agent

**Version:** 0.1 — Phase 0  
**Date:** 2026-11-26  
**Base URL:** `/api/v1`  
**Format:** JSON  
**Auth:** None (MVP — single-user mode)

---

## 1. API Design Principles

- REST conventions: nouns in paths, HTTP verbs for actions.
- All request bodies validated with Pydantic.
- All response bodies are typed Pydantic models.
- Errors use RFC 7807 Problem Details format.
- HTTP status codes are semantically correct.
- No business logic in routers — routers delegate to services.
- All endpoints have OpenAPI documentation strings.

---

## 2. Error Response Format

All errors return this structure:

```json
{
  "type": "https://docs.ria.example/errors/not-found",
  "title": "Session not found",
  "status": 404,
  "detail": "Research session abc123 does not exist.",
  "instance": "/api/v1/research/abc123"
}
```

**Standard error codes:**

| HTTP Status | When Used |
|------------|-----------|
| 400 | Invalid request body / validation error |
| 404 | Resource not found |
| 409 | Conflict (e.g. session already running) |
| 422 | Unprocessable entity (Pydantic validation) |
| 429 | Rate limit exceeded |
| 500 | Internal server error |
| 503 | Dependency unavailable (DB connection) |

---

## 3. Endpoints

---

### 3.1 Health Check

#### `GET /health`

Returns application health status.

**Response `200 OK`:**
```json
{
  "status": "healthy",
  "version": "0.1.0",
  "database": "connected",
  "timestamp": "2026-11-26T17:00:00Z"
}
```

**Response `503 Service Unavailable`:**
```json
{
  "status": "unhealthy",
  "database": "disconnected",
  "timestamp": "2026-11-26T17:00:00Z"
}
```

---

### 3.2 Research Sessions

#### `POST /api/v1/research`

Submit a new research question. Starts research asynchronously.

**Request body:**
```json
{
  "question": "Are small language models more suitable than large language models for running AI applications locally?",
  "depth": "standard",
  "date_from": "2020-01-01",
  "date_to": null
}
```

**Request schema:**
| Field | Type | Required | Constraints |
|-------|------|----------|-------------|
| `question` | string | Yes | 10–2000 characters |
| `depth` | enum | No | `"standard"` (default) \| `"thorough"` |
| `date_from` | date string | No | ISO 8601 date |
| `date_to` | date string | No | ISO 8601 date, must be ≥ date_from |

**Response `202 Accepted`:**
```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "created_at": "2026-11-26T17:00:00Z",
  "question": "Are small language models more suitable...",
  "depth": "standard"
}
```

**Response `400 Bad Request`:** Invalid input (question too short/long, invalid date).

---

#### `GET /api/v1/research`

List research sessions (history).

**Query parameters:**
| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `page` | int | 1 | Page number |
| `page_size` | int | 20 | Results per page (max 100) |
| `status` | string | null | Filter by status |

**Response `200 OK`:**
```json
{
  "items": [
    {
      "session_id": "550e8400-...",
      "question": "Are small language models...",
      "status": "completed",
      "created_at": "2026-11-26T17:00:00Z",
      "completed_at": "2026-11-26T17:08:30Z",
      "total_sources": 32,
      "coverage_score": 0.87
    }
  ],
  "total": 15,
  "page": 1,
  "page_size": 20
}
```

---

#### `GET /api/v1/research/{session_id}`

Get full session detail including current status.

**Path parameters:**
| Param | Type | Description |
|-------|------|-------------|
| `session_id` | UUID | Research session ID |

**Response `200 OK`:**
```json
{
  "session_id": "550e8400-...",
  "question": "Are small language models...",
  "depth": "standard",
  "status": "running",
  "current_node": "evidence_extractor",
  "iteration_count": 2,
  "total_sources": 28,
  "coverage_score": 0.62,
  "started_at": "2026-11-26T17:00:05Z",
  "completed_at": null,
  "error_message": null,
  "agent_version": "0.1.0"
}
```

**Response `404 Not Found`:** Session does not exist.

---

#### `GET /api/v1/research/{session_id}/progress`

Polling endpoint for live progress. Called every 2 seconds by the frontend.

**Response `200 OK`:**
```json
{
  "session_id": "550e8400-...",
  "status": "running",
  "current_stage": "Extracting evidence from 28 sources",
  "current_node": "evidence_extractor",
  "iteration_count": 2,
  "max_iterations": 3,
  "total_sources": 28,
  "coverage_score": 0.62,
  "coverage_threshold": 0.75,
  "subquestion_coverage": {
    "total": 7,
    "covered": 5,
    "uncovered": 2
  },
  "nodes_completed": [
    "research_planner",
    "query_generator",
    "search_executor",
    "result_normalizer",
    "deduplicator",
    "relevance_ranker"
  ],
  "nodes_remaining": [
    "evidence_extractor",
    "coverage_evaluator",
    "evidence_synthesizer",
    "contradiction_analyzer",
    "citation_verifier",
    "report_generator"
  ],
  "elapsed_seconds": 145,
  "estimated_remaining_seconds": null
}
```

---

#### `POST /api/v1/research/{session_id}/cancel`

Request cancellation of a running research session.

**Response `202 Accepted`:**
```json
{
  "session_id": "550e8400-...",
  "status": "cancellation_requested",
  "message": "Cancellation requested. The session will stop at the next checkpoint."
}
```

**Response `409 Conflict`:** Session is not in a cancellable state (already completed, failed, etc.).

**Note:** Cancellation is cooperative — the agent checks the cancellation flag between nodes. It is not immediate.

---

### 3.3 Research Plan

#### `GET /api/v1/research/{session_id}/plan`

Retrieve the structured research plan.

**Response `200 OK`:**
```json
{
  "plan_id": "...",
  "session_id": "...",
  "main_question": "Are small language models more suitable...",
  "research_objectives": [
    "Compare task performance between SLMs and LLMs",
    "Assess hardware requirements for local deployment"
  ],
  "scope": "Focus on locally-deployable models released 2020-2026",
  "subquestions": [
    {
      "id": "...",
      "question_text": "How do SLMs compare with LLMs in task performance on standard benchmarks?",
      "order_index": 0,
      "is_covered": true,
      "evidence_count": 5
    },
    {
      "id": "...",
      "question_text": "What hardware is required to run SLMs vs LLMs locally?",
      "order_index": 1,
      "is_covered": false,
      "evidence_count": 1
    }
  ],
  "comparison_dimensions": ["performance", "latency", "cost", "hardware", "privacy"],
  "research_strategy": "Start with benchmark comparison papers, then hardware surveys, then cost analyses.",
  "potential_gaps": ["Sparse recent literature on SLM privacy guarantees"]
}
```

**Response `404 Not Found`:** Plan not yet created (session too early in pipeline).

---

### 3.4 Sources

#### `GET /api/v1/research/{session_id}/sources`

List all sources discovered in a research session.

**Query parameters:**
| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `page` | int | 1 | Page |
| `page_size` | int | 20 | Max 100 |
| `sort_by` | string | `relevance` | `relevance` \| `year` \| `citations` |
| `has_abstract` | bool | null | Filter by abstract availability |

**Response `200 OK`:**
```json
{
  "items": [
    {
      "source_id": "...",
      "title": "Efficient Small Language Models for Edge Inference",
      "authors": [{"name": "Smith, J."}, {"name": "Lee, K."}],
      "publication_year": 2024,
      "doi": "10.1234/example",
      "venue": "NeurIPS 2024",
      "url": "https://arxiv.org/abs/2401.xxxxx",
      "citation_count": 48,
      "publication_type": "conference-paper",
      "relevance_score": 0.91,
      "has_abstract": true,
      "primary_provider": "semantic_scholar",
      "providers": ["semantic_scholar", "arxiv"]
    }
  ],
  "total": 32,
  "page": 1,
  "page_size": 20
}
```

---

#### `GET /api/v1/research/{session_id}/sources/{source_id}`

Get full source detail including all provider records and evidence.

**Response `200 OK`:**
```json
{
  "source_id": "...",
  "session_id": "...",
  "title": "...",
  "abstract": "Full abstract text...",
  "authors": [...],
  "publication_year": 2024,
  "doi": "10.1234/example",
  "venue": "NeurIPS 2024",
  "url": "...",
  "citation_count": 48,
  "relevance_score": 0.91,
  "relevance_factors": {
    "query_match": 0.9,
    "recency": 0.8,
    "citation_count": 0.7,
    "metadata_completeness": 1.0
  },
  "metadata_completeness": 1.0,
  "provider_records": [
    {
      "provider": "semantic_scholar",
      "provider_id": "abc123",
      "source_url": "https://api.semanticscholar.org/graph/v1/paper/abc123",
      "retrieved_at": "2026-11-26T17:02:00Z"
    }
  ],
  "evidence_items": [
    {
      "evidence_id": "...",
      "key_findings": "...",
      "relevance_score": 0.88
    }
  ]
}
```

---

### 3.5 Evidence

#### `GET /api/v1/research/{session_id}/evidence`

List all evidence extracted in a session.

**Query parameters:**
| Param | Type | Description |
|-------|------|-------------|
| `subquestion_id` | UUID | Filter by subquestion |
| `evidence_type` | string | Filter by evidence type |
| `page` | int | Page |
| `page_size` | int | Max 100 |

**Response `200 OK`:**
```json
{
  "items": [
    {
      "evidence_id": "...",
      "source_id": "...",
      "source_title": "Efficient Small Language Models...",
      "subquestion_id": "...",
      "subquestion_text": "How do SLMs compare with LLMs in task performance?",
      "research_objective": "Benchmark SLMs against LLMs on standard NLP tasks",
      "methodology": "Empirical comparison using MMLU, HellaSwag, TruthfulQA",
      "dataset_or_setting": "MMLU (57 subjects), HellaSwag, TruthfulQA",
      "key_findings": "7B parameter SLMs achieve 78% of LLM performance on MMLU while requiring 8x less VRAM",
      "limitations": "Limited to English-language benchmarks",
      "supporting_passage": "Our 7B model achieved 72.3% on MMLU vs 93.1% for GPT-4...",
      "evidence_type": "empirical",
      "relevance_score": 0.88,
      "extraction_confidence": "high"
    }
  ],
  "total": 28,
  "page": 1
}
```

---

### 3.6 Report

#### `GET /api/v1/research/{session_id}/report`

Retrieve the final research report.

**Response `200 OK`:**
```json
{
  "report_id": "...",
  "session_id": "...",
  "title": "Small vs Large Language Models for Local AI Applications: A Research Analysis",
  "executive_summary": "...",
  "research_question": "...",
  "scope": "...",
  "methodology_summary": "...",
  "process_summary": "...",
  "key_findings": [
    {
      "subquestion": "Task performance comparison",
      "finding": "...",
      "supporting_claim_ids": ["..."],
      "confidence": "supported"
    }
  ],
  "consensus_findings": ["..."],
  "contradictory_findings": [
    {
      "aspect": "Energy efficiency metrics",
      "source_a_id": "...",
      "source_b_id": "...",
      "description": "...",
      "explanation": "..."
    }
  ],
  "research_gaps": ["...", "..."],
  "limitations": "This analysis is based on paper abstracts only. Full methodology details may differ from what was extractable. Research stopped after 3 iterations due to iteration limit.",
  "conclusion": "...",
  "references": [
    {
      "ref_id": "1",
      "source_id": "...",
      "title": "...",
      "authors": "Smith, J., Lee, K.",
      "year": 2024,
      "doi": "10.1234/example",
      "url": "...",
      "citation_status": "verified"
    }
  ],
  "citation_summary": {
    "total": 18,
    "verified": 14,
    "partially_supported": 3,
    "unverified": 1,
    "unsupported": 0
  },
  "coverage_summary": {
    "total_subquestions": 7,
    "covered": 6,
    "coverage_score": 0.86
  },
  "total_sources_found": 47,
  "total_sources_used": 18,
  "iterations_completed": 2,
  "research_stopped_reason": null,
  "generated_at": "2026-11-26T17:08:30Z"
}
```

**Response `404 Not Found`:** Report not yet generated (research incomplete).

**Response `409 Conflict`:** Research failed before report generation.

---

## 4. API Versioning

All endpoints are under `/api/v1/`.

When breaking changes are needed in future, `/api/v2/` will be introduced with an explicit deprecation timeline.

---

## 5. Rate Limiting (MVP)

MVP does not enforce rate limiting on API endpoints (single-user mode).

Planned for multi-user: 10 requests/minute per IP, 1 active research run per session.

---

## 6. OpenAPI / Swagger

FastAPI generates OpenAPI documentation automatically.

Available at:
- `/docs` — Swagger UI
- `/redoc` — ReDoc
- `/openapi.json` — Raw schema

All endpoints include:
- Description
- Request schema
- Response schemas (200, 400, 404, 500 at minimum)
- Example values

---

## 7. Implementation Order

| Phase | Endpoints |
|-------|-----------|
| Phase 1 | `GET /health` |
| Phase 2 | `POST /api/v1/research`, `GET /api/v1/research`, `GET /api/v1/research/{id}` |
| Phase 9 | `GET /api/v1/research/{id}/progress`, `POST /api/v1/research/{id}/cancel` |
| Phase 10 | `GET /api/v1/research/{id}/plan`, `GET /api/v1/research/{id}/sources`, `GET /api/v1/research/{id}/sources/{source_id}` |
| Phase 11 | `GET /api/v1/research/{id}/evidence`, `GET /api/v1/research/{id}/report` |
