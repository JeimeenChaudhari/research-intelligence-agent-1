/**
 * Clearly separated Phase 12 preview mock data.
 * Phase 13 replaces these fallbacks with live backend API calls.
 */
import type {
  EvidenceItemResponse,
  ReportResponse,
  ResearchListResponse,
  ResearchProgressResponse,
  SourceDetailResponse,
} from "@/types/api";

export const MOCK_SESSION_ID = "demo-slm-vs-llm-session";

export const MOCK_PROGRESS: ResearchProgressResponse = {
  session_id: MOCK_SESSION_ID,
  status: "completed",
  current_node: "completion_handler",
  iteration_count: 2,
  max_iterations: 3,
  total_sources: 24,
  coverage_score: 0.86,
  coverage_threshold: 0.7,
  cancellation_requested: false,
  nodes_completed: [
    "research_planner",
    "query_generator",
    "search_executor",
    "deduplicate_and_rank",
    "evidence_extractor",
    "coverage_evaluator",
    "gap_analyzer",
    "synthesize",
    "citation_verifier",
    "report_generator",
    "completion_handler",
  ],
};

export const MOCK_REPORT: ReportResponse = {
  report_id: "rep-demo-1",
  session_id: MOCK_SESSION_ID,
  title: "Small vs. Large Language Models for Local AI Applications",
  executive_summary:
    "Quantized 3B-8B small language models (SLMs) provide practical latency and privacy advantages on consumer hardware (6-12GB VRAM) while trailing frontier LLMs on broad multi-step reasoning.",
  research_question:
    "Are small language models more suitable than large language models for running AI applications locally?",
  scope: "Open-weight language models evaluated on local/edge hardware (2022-2026).",
  methodology_summary:
    "Multi-provider academic search across OpenAlex, Semantic Scholar, arXiv, and Crossref with abstract-only evidence extraction.",
  process_summary:
    "Executed 2 iterative research cycles, deduplicated 24 unique sources, and verified citations against the retrieved dataset.",
  key_findings: [
    {
      subquestion: "How do SLMs compare with LLMs in task performance?",
      finding:
        "7B-8B models retain ~75-85% of frontier LLM accuracy on focused domain tasks after task-specific fine-tuning, though zero-shot complex reasoning remains weaker.",
      confidence: "supported",
    },
    {
      subquestion: "What hardware and VRAM are required for local inference?",
      finding:
        "4-bit quantized 7B models fit comfortably in 5-6GB VRAM, enabling execution on consumer GPUs and Apple Silicon laptops.",
      confidence: "supported",
    },
  ],
  consensus_findings: [
    "4-bit quantization substantially lowers VRAM requirements with modest perplexity degradation.",
    "Local inference eliminates external API data transmission, improving privacy guarantees.",
  ],
  contradictory_findings: [
    {
      evidence_a_key: "openalex:W1",
      evidence_b_key: "arxiv:2402.01234",
      contradiction_type: "methodological",
      aspect: "Energy efficiency per token",
      description: "Studies report conflicting energy-per-token rankings between SLMs and batched LLMs.",
      explanation:
        "Single-user batch=1 benchmarks favor SLMs, whereas high-throughput server batching amortizes LLM compute.",
    },
  ],
  research_gaps: [
    "Limited standardized thermal/battery benchmarks across mobile NPU devices.",
  ],
  limitations:
    "This analysis is based on paper abstracts only; full-text methodology, experimental details, and results may differ from what was extractable.",
  conclusion:
    "SLMs are generally more suitable for privacy-sensitive, latency-bounded local applications on consumer hardware, whereas LLMs remain preferable when broad reasoning accuracy outweighs local resource constraints.",
  recommendations: [
    "Use 4-bit quantized 7B-8B models for consumer 8GB VRAM targets.",
    "Validate domain accuracy with task-specific benchmarks before replacing frontier APIs.",
  ],
  references: [
    {
      ref_id: "1",
      source_key: "openalex:W1",
      title: "Efficient Small Language Models for Edge Inference",
      authors: "Jane Doe, Alex Smith",
      year: 2024,
      doi: "10.1000/slm-edge",
      url: "https://doi.org/10.1000/slm-edge",
      citation_status: "verified",
    },
    {
      ref_id: "2",
      source_key: "arxiv:2402.01234",
      title: "Energy Tradeoffs in Batched vs Local Language Model Serving",
      authors: "Sam Lee",
      year: 2024,
      doi: null,
      url: "https://arxiv.org/abs/2402.01234",
      citation_status: "unverified",
    },
  ],
  citation_summary: {
    total: 2,
    verified: 1,
    partially_supported: 0,
    unverified: 1,
    unsupported: 0,
    invalid: 0,
  },
  coverage_summary: {
    coverage_score: 0.86,
    coverage_threshold: 0.7,
    total_subquestions: 7,
    covered_count: 6,
    is_heuristic: true,
  },
  total_sources_found: 24,
  total_sources_used: 2,
  iterations_completed: 2,
  research_stopped_reason: null,
  generated_at: "2026-11-27T12:00:00Z",
};

export const MOCK_EVIDENCE: EvidenceItemResponse[] = [
  {
    evidence_id: "ev-demo-1",
    source_id: "src-demo-1",
    subquestion_id: null,
    research_objective: "Evaluate 4-bit quantized 7B SLMs on consumer GPUs",
    methodology: "Empirical benchmark across MMLU and GSM8K",
    dataset_or_setting: "MMLU, GSM8K on RTX 4060 (8GB VRAM)",
    key_findings: "4-bit quantized 7B models run at 42 tokens/sec within 5.2GB VRAM.",
    limitations: "Evaluated on English-only benchmarks.",
    supporting_passage: "Quantized 7B inference achieved 42 tok/s using 5.2GB VRAM.",
    evidence_type: "benchmark",
    relevance_score: 0.92,
    extraction_confidence: "high",
    has_missing_fields: false,
  },
  {
    evidence_id: "ev-demo-2",
    source_id: "src-demo-2",
    subquestion_id: null,
    research_objective: "Compare batched datacenter LLM energy vs local SLM inference",
    methodology: null,
    dataset_or_setting: "H100 server vs Apple M2 Max",
    key_findings: "Server batching reduces per-token energy at high concurrency, while local SLMs win at batch=1.",
    limitations: null,
    supporting_passage: null,
    evidence_type: "empirical",
    relevance_score: 0.85,
    extraction_confidence: "medium",
    has_missing_fields: true,
  },
];

export const MOCK_SOURCES: SourceDetailResponse[] = [
  {
    source_id: "src-demo-1",
    session_id: MOCK_SESSION_ID,
    title: "Efficient Small Language Models for Edge Inference",
    abstract:
      "We benchmark 4-bit quantized 3B-8B small language models on consumer GPUs, demonstrating 42 tokens/sec throughput within 5.2GB VRAM.",
    authors: [{ name: "Jane Doe" }, { name: "Alex Smith" }],
    publication_year: 2024,
    doi: "10.1000/slm-edge",
    venue: "NeurIPS",
    url: "https://doi.org/10.1000/slm-edge",
    citation_count: 48,
    publication_type: "conference-paper",
    relevance_score: 0.92,
    relevance_factors: { query_match: 0.9, recency: 0.9, citation: 0.6 },
    metadata_completeness: 1.0,
    has_abstract: true,
    primary_provider: "openalex",
    providers: ["openalex", "semantic_scholar"],
  },
  {
    source_id: "src-demo-2",
    session_id: MOCK_SESSION_ID,
    title: "Energy Tradeoffs in Batched vs Local Language Model Serving",
    abstract:
      "We compare energy consumption per generated token between batched datacenter LLMs and single-user local SLMs.",
    authors: [{ name: "Sam Lee" }],
    publication_year: 2024,
    doi: null,
    venue: "arXiv",
    url: "https://arxiv.org/abs/2402.01234",
    citation_count: 14,
    publication_type: "preprint",
    relevance_score: 0.85,
    relevance_factors: { query_match: 0.82, recency: 0.9, citation: 0.4 },
    metadata_completeness: 0.86,
    has_abstract: true,
    primary_provider: "arxiv",
    providers: ["arxiv"],
  },
];

export const MOCK_HISTORY: ResearchListResponse = {
  items: [
    {
      session_id: MOCK_SESSION_ID,
      question:
        "Are small language models more suitable than large language models for running AI applications locally?",
      depth: "standard",
      status: "completed",
      created_at: "2026-11-27T11:50:00Z",
      completed_at: "2026-11-27T12:00:00Z",
      total_sources: 24,
      coverage_score: 0.86,
    },
  ],
  total: 1,
  page: 1,
  page_size: 20,
};
