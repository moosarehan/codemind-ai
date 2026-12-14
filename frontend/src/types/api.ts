export interface User {
  id: string;
  email: string;
  display_name: string;
  is_admin: boolean;
}

export interface Workspace {
  id: string;
  name: string;
  role: string;
  repository_count: number;
}

export interface Snapshot {
  id: string;
  commit_sha: string | null;
  branch: string | null;
  status: string;
  file_count: number;
  chunk_count: number;
  symbol_count: number;
  commit_count: number;
  embedding_model: string;
  embedding_dimensions: number | null;
  history_truncated: boolean;
  created_at: string;
  published_at: string | null;
  error: string | null;
  active?: boolean;
}

export interface Job {
  id: string;
  job_type: string;
  status: string;
  stage: string | null;
  progress: number;
  message: string | null;
  error: string | null;
  attempts: number;
  snapshot_id: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface Repository {
  id: string;
  workspace_id: string;
  name: string;
  source_kind: string;
  source_url: string | null;
  branch: string | null;
  status: string;
  git_history_available: boolean;
  git_history_note: string | null;
  active_snapshot: Snapshot | null;
  reindex_required: boolean;
  latest_job: Job | null;
  created_at: string;
}

export interface Conversation {
  id: string;
  thread_id: string;
  title: string;
  repository_id: string;
  repository_name: string | null;
  snapshot_id: string | null;
  snapshot_commit: string | null;
  is_latest_snapshot: boolean;
  message_count: number;
  updated_at: string;
  busy: boolean;
}

export interface CitationT {
  number: number;
  evidence_id: string;
  source_type: string;
  citation_type?: string;
  label: string;
  file_path: string | null;
  start_line: number | null;
  end_line: number | null;
  page_number: number | null;
  commit_sha: string | null;
  url: string | null;
  chunk_id: string | null;
  snapshot_id: string | null;
  snippet?: string;
}

export interface ReflectionSummary {
  id: string;
  retrieval_required: boolean | null;
  grounding_label: string | null;
  usefulness_score: number | null;
  sufficiency_status: string | null;
  retrieval_attempts: number;
  generation_attempts: number;
  llm_calls: number;
  latency_ms: number;
  route: string[];
  final_status: string | null;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  status: string;
  created_at: string;
  snapshot_id: string | null;
  meta?: Record<string, unknown> | null;
  citations: CitationT[];
  reflection: ReflectionSummary | null;
}

export interface ReflectionEvent {
  node: string;
  status: string;
  summary: string;
  data: Record<string, any>;
  duration_ms: number;
}

export interface ReflectionReport {
  run_id: string;
  question: string;
  standalone_question: string;
  retrieval_required: boolean;
  retrieval_decision: string | null;
  intent: string | null;
  decision_confidence: number | null;
  decision_reason: string | null;
  safeguard_overrides: string[];
  retrieval_sources: string[];
  retrieval_query_count: number;
  qdrant_queries: number;
  tool_calls: Record<string, number>;
  retrieved_count: number;
  evidence_count: number;
  relevant_count: number;
  rejected_count: number;
  relevance_grades: { evidence_id: string; label: string; score: number; explanation: string }[];
  sufficiency: Record<string, any>;
  sufficiency_status: string | null;
  grounding_label: string | null;
  grounding_deterministic: Record<string, any> | null;
  claims: { claim_id: string; text: string; status: string; cited_evidence: string[]; explanation: string }[];
  usefulness_score: number | null;
  usefulness: Record<string, any>;
  usefulness_threshold: number;
  retrieval_attempts: number;
  generation_attempts: number;
  max_retries: { retrieval: number; generation: number };
  route: string[];
  events: ReflectionEvent[];
  final_status: string;
  limitations: string[];
  model_usage: { llm_calls: number; embedding_calls: number; prompt_tokens: number; completion_tokens: number; by_node: Record<string, any> };
  models: Record<string, any>;
  latency_ms: number;
  timing_ms: Record<string, number>;
  note: string;
}

export interface SymbolT {
  id: string;
  name: string;
  qualified_name: string;
  symbol_type: string;
  file_path: string;
  start_line: number;
  end_line: number;
  signature?: string | null;
  is_test?: boolean;
}

export interface Statistics {
  [key: string]: unknown;
}

export interface TreeFile {
  path: string;
  language: string | null;
  category: string;
  size: number;
  lines: number;
  parse_status: string | null;
}

export interface CommitListItem {
  sha: string;
  message: string;
  author_name: string | null;
  committed_at: string | null;
  files_changed: number;
  insertions: number;
  deletions: number;
}

export interface CommitList {
  items: CommitListItem[];
  history_available: boolean;
  history_note: string | null;
  total?: number;
}

export interface CommitFile {
  path: string;
  old_path: string | null;
  change_type: string;
  additions: number;
  deletions: number;
  diff: string | null;
}

export interface CommitDetail {
  sha: string;
  parents: string[];
  author_name: string | null;
  committed_at: string | null;
  message: string;
  url: string | null;
  files: CommitFile[];
  related_issues: { external_id: string; title: string }[];
  related_pull_requests: { number: number; title: string }[];
}

export interface IssueItem {
  provider: string;
  external_id: string;
  title: string;
  state: string | null;
  labels: unknown;
  url: string | null;
  body: string;
  linked_commits: string[] | null;
  comments: unknown;
}

export interface PullRequestItem {
  provider: string;
  number: number;
  title: string;
  state: string | null;
  url: string | null;
  body: string;
  merged_at: string | null;
  commits: string[] | null;
  review_comments: unknown;
}

export interface GraphStructure {
  nodes: string[];
  edges: { source: string; target: string; label: string | null }[];
}

export interface ChatFinal {
  run_id: string;
  answer: string;
  citations: CitationT[];
  status: string | null;
  limitations: string[];
  report: ReflectionReport;
  snapshot_id: string | null;
}
