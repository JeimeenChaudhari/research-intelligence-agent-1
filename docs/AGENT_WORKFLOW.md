# Agent Workflow Design
# Research Intelligence Agent

**Version:** 0.1 — Phase 0  
**Date:** 2026-11-26  
**Framework:** LangGraph StateGraph

---

## 1. Design Philosophy

The agent follows a **plan → search → evaluate → iterate → synthesize** loop. This is not a ReAct agent (no open-ended tool selection). It is a **structured workflow** where each step has a defined purpose, deterministic stopping conditions, and typed state transitions.

Key constraints:
- The LLM is used only where natural language reasoning is genuinely needed.
- All routing decisions use deterministic Python code (never ask the LLM to decide whether to continue).
- Every node validates its LLM output with Pydantic before proceeding.
- The agent never runs indefinitely.

---

## 2. State Schema

```python
from typing import TypedDict, Optional
from uuid import UUID
from datetime import datetime

class ResearchState(TypedDict):
    # Identity
    session_id: str
    
    # Input
    question: str
    depth: str  # 'standard' | 'thorough'
    date_from: Optional[str]
    date_to: Optional[str]
    
    # Plan
    research_plan: Optional[ResearchPlan]        # Pydantic model
    subquestions: list[Subquestion]
    
    # Search
    search_queries: list[SearchQuery]            # all queries ever generated
    executed_queries: set[str]                   # (query_text, provider) tuples — prevents re-execution
    
    # Sources
    raw_sources: list[RawResult]                 # all retrieved, before dedup
    normalized_sources: list[NormalizedSource]   # after normalization
    deduplicated_sources: list[NormalizedSource] # after dedup
    ranked_sources: list[RankedSource]           # after ranking
    
    # Evidence
    evidence_items: list[Evidence]               # structured extraction results
    
    # Evaluation
    coverage_score: float                        # 0.0 to 1.0
    subquestion_coverage: dict[str, CoverageResult]
    identified_gaps: list[ResearchGap]
    
    # Synthesis
    claims: list[Claim]
    contradictions: list[Contradiction]
    
    # Citation verification
    citation_checks: list[CitationCheck]
    
    # Report
    report: Optional[ResearchReport]
    
    # Control flow
    iteration_count: int
    max_iterations: int
    max_sources: int
    consecutive_empty_iterations: int
    is_cancelled: bool
    stop_reason: Optional[str]
    
    # Bookkeeping
    current_node: str
    errors: list[NodeError]
    execution_logs: list[ExecutionLog]
```

**Design rules:**
- State fields are never deleted mid-graph — only appended or updated.
- Lists accumulate (new sources are appended, not replaced).
- Sets are used for deduplication lookups (executed queries).
- Control flow variables (`iteration_count`, `is_cancelled`) are updated by deterministic code, never LLMs.

---

## 3. Node Specifications

### Node 1: `research_planner`

**Type:** LLM (Gemini structured output)  
**Runs:** Once  
**Input:** `question`, `depth`, `date_from`, `date_to`  
**Output:** Updates `research_plan`, `subquestions`

**Prompt design:**
```
You are a systematic research planner. Given a research question, produce a structured research plan.

Research Question: {question}
Depth: {depth}
Date Range: {date_from} to {date_to}

Output the following JSON structure:
{schema_description}

Rules:
- Generate 5-10 subquestions that together fully answer the main question.
- Subquestions must be distinct and non-overlapping.
- Research objectives must be concrete and measurable.
- Do not generate queries yet — only plan.
- If the question is ambiguous, note the ambiguity in research_strategy.
```

**Validation:**
- Pydantic validates `ResearchPlan`.
- Must have ≥ 2 subquestions.
- Must have ≥ 1 research objective.
- If validation fails: retry once with explicit error feedback in prompt.

**Error handling:**
- After 3 failures → set `stop_reason = "planner_failed"` → route to `completion_handler`.

---

### Node 2: `query_generator`

**Type:** LLM (Gemini structured output)  
**Runs:** Once initially; re-runs on gap iterations  
**Input:** `research_plan`, `subquestions`, `identified_gaps` (on re-runs), `executed_queries`  
**Output:** Appends to `search_queries`

**On initial run:**
- Generates 2–3 query variations per subquestion.
- Generates queries for each provider's syntax conventions.

**On gap re-run:**
- Receives `identified_gaps` from previous `gap_analyzer` node.
- Generates targeted queries for uncovered subquestions.
- Must not regenerate queries already in `executed_queries`.

**Output schema:**
```python
class GeneratedQueries(BaseModel):
    queries: list[SearchQuery]  # Each has: text, target_subquestion_id, rationale

class SearchQuery(BaseModel):
    query_text: str
    target_subquestion_id: Optional[str]
    rationale: str  # Why this query targets the gap
```

---

### Node 3: `search_executor`

**Type:** Async I/O (no LLM)  
**Runs:** Every iteration  
**Input:** `search_queries` (new, not yet executed), `executed_queries`  
**Output:** Appends to `raw_sources`

**Execution:**
```python
async def search_executor(state: ResearchState) -> dict:
    new_queries = [q for q in state["search_queries"] 
                   if (q.text, q.provider) not in state["executed_queries"]]
    
    # Fan out to all providers concurrently
    tasks = [source_client.search(query) for query in new_queries]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    # Handle partial failures
    successful_results = []
    for result, query in zip(results, new_queries):
        if isinstance(result, Exception):
            log_error(query, result)
        else:
            successful_results.extend(result)
            mark_executed(query)
    
    return {"raw_sources": state["raw_sources"] + successful_results}
```

**Failure handling:**
- Any single provider failing does not stop the node.
- All failures are logged in `execution_logs`.
- If ALL providers fail → log and continue (downstream nodes handle empty results).

---

### Node 4: `result_normalizer`

**Type:** Deterministic (no LLM)  
**Runs:** Every iteration  
**Input:** `raw_sources` (new items since last run)  
**Output:** Appends to `normalized_sources`

**Per-source normalization:**
1. Validate required fields.
2. Normalize DOI format (`10.xxxxx/...` lowercase).
3. Normalize title (strip HTML entities, whitespace).
4. Parse authors into structured list.
5. Set `has_abstract` and `metadata_completeness` score.
6. Assign internal `source_id`.

**Missing field handling:**
- `doi` = `None` (not `""`, not `"unknown"`).
- `citation_count` = `None` (not `0`).
- `abstract` = `None` → `has_abstract = False`.

---

### Node 5: `deduplicator`

**Type:** Deterministic (no LLM)  
**Runs:** Every iteration  
**Input:** All `normalized_sources` (cumulative across iterations)  
**Output:** Updates `deduplicated_sources`

**Deduplication algorithm:**
```
Priority 1 — DOI match (exact, normalized):
  If two sources have the same DOI → merge, keep canonical record

Priority 2 — Provider ID match:
  If source A from OpenAlex has same OpenAlex ID as source B → merge

Priority 3 — Title + Year + First Author similarity:
  Normalized title match (lowercase, punctuation stripped) AND
  Same publication year AND
  First author last name match (fuzzy ≥ 0.9)
  → flag as probable duplicate, merge conservatively

Priority 4 — All others:
  Treat as distinct sources
```

**Merge rules:**
- Canonical record is from the provider with the highest metadata completeness.
- All provider IDs are preserved in `source_provider_records`.
- `provider_ids` JSONB is updated with all matched providers.

---

### Node 6: `relevance_ranker`

**Type:** Deterministic (no LLM)  
**Runs:** Every iteration  
**Input:** `deduplicated_sources`, `research_plan`  
**Output:** Updates `ranked_sources`

**Scoring formula:**

```python
relevance_score = (
    0.35 * query_match_score +      # TF-IDF similarity between abstract and query
    0.25 * subquestion_match_score + # Best match across all subquestions
    0.20 * recency_score +           # 1.0 for current year, decaying to 0.5 for 5+ years old
    0.10 * citation_score +          # Normalized log(citation_count + 1)
    0.10 * completeness_score        # metadata_completeness
)
```

**Notes:**
- Query match uses simple TF-IDF or BM25 (no LLM, no embeddings).
- Scores are stored with their component breakdown in `relevance_factors`.
- Scores are documented as heuristics, not scientifically validated rankings.
- Sources with `has_abstract = False` receive a 20% score penalty.

---

### Node 7: `evidence_extractor`

**Type:** LLM (Gemini structured output)  
**Runs:** Every iteration  
**Input:** Top N `ranked_sources` (those with `relevance_score ≥ 0.5` and `has_abstract = True`)  
**Output:** Appends to `evidence_items`

**Per-source extraction prompt:**
```
You are a systematic research evidence extractor.

Source:
Title: {title}
Abstract: {abstract}
Publication Year: {year}
Venue: {venue}

Research Context:
Main Question: {main_question}
Subquestion: {most_relevant_subquestion}

Extract structured evidence. If information is not stated in the abstract, 
set the field to null — do not infer or fabricate.

Output: {Evidence schema}
```

**Concurrency:** Extractions run in batches of 5 to stay within rate limits.

**Deduplication:** A source already in `evidence_items` is not re-extracted.

**Failure handling:** If a single extraction fails (invalid output after retries), log the error and continue with next source. Never block the pipeline on a single extraction failure.

---

### Node 8: `coverage_evaluator`

**Type:** Deterministic (no LLM)  
**Runs:** Every iteration  
**Input:** `evidence_items`, `subquestions`  
**Output:** Updates `coverage_score`, `subquestion_coverage`

**Algorithm:**
```python
for subquestion in subquestions:
    relevant_evidence = [e for e in evidence_items 
                         if e.subquestion_id == subquestion.id 
                         and e.relevance_score >= 0.5]
    
    if len(relevant_evidence) >= 2:
        subquestion_coverage[subquestion.id] = "covered"
    elif len(relevant_evidence) == 1:
        subquestion_coverage[subquestion.id] = "partial"
    else:
        subquestion_coverage[subquestion.id] = "uncovered"

covered = sum(1 for c in subquestion_coverage.values() if c == "covered")
partial = sum(1 for c in subquestion_coverage.values() if c == "partial")
total = len(subquestions)

coverage_score = (covered + 0.5 * partial) / total
```

**Thresholds:**
- `standard` depth: continue if `coverage_score < 0.70`
- `thorough` depth: continue if `coverage_score < 0.85`

---

### Conditional Edge: `route_research_decision`

**Type:** Deterministic function  
**Evaluates:**

```python
def route_research_decision(state: ResearchState) -> str:
    # Hard stops first
    if state["is_cancelled"]:
        return "completion_handler"
    
    if state["iteration_count"] >= state["max_iterations"]:
        state["stop_reason"] = f"max_iterations_reached:{state['max_iterations']}"
        return "evidence_synthesizer"
    
    if len(state["deduplicated_sources"]) >= state["max_sources"]:
        state["stop_reason"] = f"max_sources_reached:{state['max_sources']}"
        return "evidence_synthesizer"
    
    if state["consecutive_empty_iterations"] >= 2:
        state["stop_reason"] = "search_saturation"
        return "evidence_synthesizer"
    
    # Coverage check
    threshold = 0.70 if state["depth"] == "standard" else 0.85
    if state["coverage_score"] >= threshold:
        return "evidence_synthesizer"
    
    # Continue researching
    return "gap_analyzer"
```

---

### Node 9: `gap_analyzer`

**Type:** LLM (Gemini structured output)  
**Runs:** Only when coverage is insufficient  
**Input:** `subquestion_coverage`, `evidence_items`, `executed_queries`  
**Output:** Updates `identified_gaps`

**Output schema:**
```python
class ResearchGap(BaseModel):
    subquestion_id: str
    gap_description: str         # What is missing
    suggested_query_directions: list[str]  # Directions for new queries
    evidence_type_needed: str    # 'empirical' | 'review' | 'benchmark' | etc.
```

After this node, the graph re-enters `query_generator` with gap context.

---

### Node 10: `evidence_synthesizer`

**Type:** LLM (Gemini structured output)  
**Runs:** Once  
**Input:** `evidence_items`, `subquestions`, `research_plan`  
**Output:** Updates `claims`

**Prompt guidance:**
- Generate one claim per key finding across subquestions.
- Each claim must reference ≥ 1 `evidence_id`.
- Claims must be classified: `consensus` / `disputed` / `synthesis` / `inference` / `gap`.
- Explicitly flag claims that go beyond what the evidence directly states.
- Do not invent findings not present in the evidence.

**Output schema:**
```python
class Claim(BaseModel):
    claim_text: str
    claim_type: Literal["consensus", "disputed", "synthesis", "inference", "gap"]
    supporting_evidence_ids: list[str]  # Must exist in evidence_items
    confidence: Literal["supported", "partially_supported", "uncertain", "inferred"]
    uncertainty_note: Optional[str]
    subquestion_id: Optional[str]
```

**Validation:** Every `evidence_id` in `supporting_evidence_ids` must exist in `evidence_items`. Hallucinated IDs cause a `ValueError`.

---

### Node 11: `contradiction_analyzer`

**Type:** LLM (Gemini structured output)  
**Runs:** Once  
**Input:** `evidence_items`, `claims`  
**Output:** Updates `contradictions`

**Prompt guidance:**
- Compare evidence items for conflicting findings.
- Do not flag different numerical results as contradictions unless the claims are truly opposed.
- Consider: different datasets, different model sizes, different evaluation metrics, different years.
- Provide an explanation grounded in the evidence.

**Output schema:**
```python
class Contradiction(BaseModel):
    evidence_a_id: str
    evidence_b_id: str
    contradiction_type: Literal["direct", "partial", "methodological", "metric_difference"]
    description: str
    explanation: str
    aspect: str  # What specifically they disagree about
```

---

### Node 12: `citation_verifier`

**Type:** Deterministic + optional Crossref API call  
**Runs:** Once  
**Input:** `claims`, `evidence_items`, `deduplicated_sources`  
**Output:** Updates `citation_checks`

**Verification pipeline per source referenced:**

```
Stage 1 — Citation text format check (regex):
  Valid DOI format: 10.XXXX/...
  → doi_format_valid = True/False

Stage 2 — Dataset existence check:
  Source ID exists in deduplicated_sources?
  → exists_in_dataset = True/False

Stage 3 — DOI resolution (Crossref API, best-effort):
  GET https://api.crossref.org/works/{doi}
  → doi_resolved = True/False
  Timeout: 5 seconds. Failure → doi_resolved = None (not False)

Stage 4 — Metadata consistency:
  Compare title / year / first author between our record and Crossref response
  → title_match, year_match, author_match

Stage 5 — Claim support assessment:
  Does the evidence item's key_findings actually support the claim text?
  → Deterministic keyword overlap check (not LLM)
  → For nuanced cases: flag as 'partially_supported'

Stage 6 — Overall status assignment:
  all checks pass → 'verified'
  exists in dataset, DOI unresolved → 'unverified'
  not in dataset → 'unsupported'
  DOI format invalid → 'invalid'
  partial metadata match → 'partially_supported'
```

**Important:** `doi_resolved = True` means Crossref returned data. It does not mean the paper's scientific content is verified.

---

### Node 13: `report_generator`

**Type:** LLM (Gemini, structured + long-form text)  
**Runs:** Once  
**Input:** All state  
**Output:** Updates `report`

**Report generation approach:**
1. Build a structured prompt containing: plan, subquestions, claims, contradictions, gaps, citation results.
2. Generate each report section separately (reduces token pressure on single prompt).
3. Assemble into `ResearchReport` Pydantic model.
4. Validate that all `source_id` references in `report.references` exist in `deduplicated_sources`.

**Mandatory disclosures:**
- Always include: "This analysis is based on paper abstracts only."
- If `stop_reason` is set: "Research stopped due to: {stop_reason}."
- If `citation_summary.unverified > 0`: explain what unverified means.

---

### Node 14: `completion_handler`

**Type:** Deterministic (no LLM)  
**Runs:** Always last  
**Input:** Full state  
**Output:** Persists to database, updates session status

```python
async def completion_handler(state: ResearchState) -> dict:
    if state["is_cancelled"]:
        await session_repo.update_status(state["session_id"], "cancelled")
        return {}
    
    if state.get("report"):
        await report_repo.save(state["report"])
        await session_repo.update_status(state["session_id"], "completed")
    else:
        await session_repo.update_status(
            state["session_id"], 
            "failed",
            error_message=state.get("stop_reason", "unknown_error")
        )
    
    return {}
```

---

## 4. Workflow Execution Contract

### 4.1 Starting the Graph

```python
# workflow.py
async def run_research_workflow(session_id: str, question: str, ...):
    initial_state = ResearchState(
        session_id=session_id,
        question=question,
        depth=depth,
        # ... all other fields initialized to empty/defaults
        iteration_count=0,
        max_iterations=3,       # configurable
        max_sources=50,         # configurable
        consecutive_empty_iterations=0,
        is_cancelled=False,
    )
    
    graph = build_research_graph()  # Compiled StateGraph
    
    async for event in graph.astream(initial_state):
        # Update session current_node in DB on each node completion
        await update_progress(session_id, event)
```

### 4.2 Cancellation Check

Cancellation is cooperative. The `route_research_decision` conditional edge checks `is_cancelled` before every potential loop iteration. A database flag is polled by a background checker that updates `state["is_cancelled"]` via LangGraph's `update_state` mechanism.

### 4.3 Error Propagation

Each node catches its own exceptions and writes to `state["errors"]`. The graph continues unless a fatal error occurs (planner failure, database unavailable). Fatal errors route to `completion_handler` which marks the session `failed`.

---

## 5. Research Budget Summary

| Parameter | Standard Depth | Thorough Depth | Configurable |
|-----------|---------------|----------------|--------------|
| Max iterations | 3 | 5 | Yes |
| Max unique sources | 50 | 100 | Yes |
| Coverage threshold | 70% | 85% | Yes |
| Execution timeout | 10 min | 20 min | Yes |
| Max queries per provider | 10 | 20 | Yes |
| Consecutive empty iterations before stop | 2 | 2 | Yes |

---

## 6. State Persistence Points

LangGraph MemorySaver snapshots state at node boundaries. Additionally, the following are persisted to PostgreSQL incrementally:

| When | What is persisted |
|------|-------------------|
| After `research_planner` | `research_plans`, `research_subquestions` |
| After each `search_executor` | `search_queries` (with results_count) |
| After `deduplicator` | `sources`, `source_provider_records` |
| After `evidence_extractor` | `evidence` items |
| After `coverage_evaluator` | `research_subquestions.is_covered`, session `coverage_score` |
| After `evidence_synthesizer` | `claims`, `claim_evidence` |
| After `contradiction_analyzer` | `contradictions` |
| After `citation_verifier` | `citation_checks` |
| After `report_generator` | `reports` |
| After `completion_handler` | `research_sessions.status`, timestamps |

This ensures the frontend can display partial results as research progresses.
