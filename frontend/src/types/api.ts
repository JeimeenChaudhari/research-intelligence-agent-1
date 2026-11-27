export type SessionStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted";

export type CitationStatus =
  | "verified"
  | "partially_supported"
  | "unverified"
  | "unsupported"
  | "invalid";

export interface ResearchCreateRequest {
  question: string;
  depth?: "standard";
  date_from?: string | null;
  date_to?: string | null;
}

export interface ResearchCreateResponse {
  session_id: string;
  status: SessionStatus;
  created_at: string;
  question: string;
  depth: string;
}

export interface ResearchSummaryItem {
  session_id: string;
  question: string;
  depth: string;
  status: SessionStatus;
  created_at: string;
  completed_at: string | null;
  total_sources: number;
  coverage_score: number | null;
}

export interface ResearchListResponse {
  items: ResearchSummaryItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface ResearchDetailResponse {
  session_id: string;
  question: string;
  depth: string;
  date_from: string | null;
  date_to: string | null;
  status: SessionStatus;
  cancellation_requested: boolean;
  current_node: string | null;
  iteration_count: number;
  total_sources: number;
  coverage_score: number | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  error_message: string | null;
  agent_version: string | null;
}

export interface ResearchProgressResponse {
  session_id: string;
  status: SessionStatus;
  current_node: string | null;
  iteration_count: number;
  max_iterations: number;
  total_sources: number;
  coverage_score: number | null;
  coverage_threshold: number;
  cancellation_requested: boolean;
  nodes_completed: string[];
}

export interface ResearchCancelResponse {
  session_id: string;
  status: string;
  message: string;
}

export interface SubquestionResponse {
  id: string;
  question_text: string;
  order_index: number;
  is_covered: boolean;
  evidence_count: number;
  coverage_notes: string | null;
}

export interface ResearchPlanResponse {
  plan_id: string;
  session_id: string;
  main_question: string;
  research_objectives: string[];
  scope: string | null;
  comparison_dimensions: string[];
  research_strategy: string | null;
  potential_gaps: string[];
  subquestions: SubquestionResponse[];
}

export interface SourceSummaryResponse {
  source_id: string;
  title: string;
  authors: Array<{ name: string; orcid?: string | null }>;
  publication_year: number | null;
  doi: string | null;
  venue: string | null;
  url: string | null;
  citation_count: number | null;
  publication_type: string | null;
  relevance_score: number | null;
  has_abstract: boolean;
  primary_provider: string | null;
  providers: string[];
}

export interface SourceListResponse {
  items: SourceSummaryResponse[];
  total: number;
  page: number;
  page_size: number;
}

export interface SourceDetailResponse extends SourceSummaryResponse {
  session_id: string;
  abstract: string | null;
  relevance_factors: Record<string, number> | null;
  metadata_completeness: number | null;
}

export interface EvidenceItemResponse {
  evidence_id: string;
  source_id: string;
  subquestion_id: string | null;
  research_objective: string | null;
  methodology: string | null;
  dataset_or_setting: string | null;
  key_findings: string;
  limitations: string | null;
  supporting_passage: string | null;
  evidence_type: string | null;
  relevance_score: number | null;
  extraction_confidence: string | null;
  has_missing_fields: boolean;
}

export interface EvidenceListResponse {
  items: EvidenceItemResponse[];
  total: number;
  page: number;
  page_size: number;
}

export interface ReportReference {
  ref_id: string;
  source_key: string;
  title: string;
  authors: string;
  year: number | null;
  doi: string | null;
  url: string | null;
  citation_status: CitationStatus;
}

export interface ReportFinding {
  subquestion: string;
  finding: string;
  confidence: string;
}

export interface ContradictionEntry {
  evidence_a_key: string;
  evidence_b_key: string;
  contradiction_type: string;
  aspect: string;
  description: string;
  explanation: string;
}

export interface ReportResponse {
  report_id: string;
  session_id: string;
  title: string;
  executive_summary: string;
  research_question: string;
  scope: string | null;
  methodology_summary: string | null;
  process_summary: string | null;
  key_findings: ReportFinding[];
  consensus_findings: string[];
  contradictory_findings: ContradictionEntry[];
  research_gaps: string[];
  limitations: string;
  conclusion: string;
  recommendations: string[];
  references: ReportReference[];
  citation_summary: Record<string, number>;
  coverage_summary: Record<string, number | boolean>;
  total_sources_found: number | null;
  total_sources_used: number | null;
  iterations_completed: number | null;
  research_stopped_reason: string | null;
  generated_at: string;
}
