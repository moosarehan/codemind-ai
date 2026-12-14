/** Human-readable names for the real LangGraph nodes (backend/app/self_rag/graph.py). */
export const NODE_META: Record<string, { label: string; live: string; group: "input" | "decide" | "direct" | "retrieve" | "grade" | "generate" | "verify" | "end" }> = {
  validate_input: { label: "Input validation", live: "Validating request", group: "input" },
  contextualize_question: { label: "Contextualization", live: "Understanding question", group: "input" },
  retrieval_decision: { label: "RETRIEVE decision", live: "Determining retrieval requirement", group: "decide" },
  direct_generation: { label: "Direct generation", live: "Answering from general knowledge", group: "direct" },
  scope_and_usefulness_check: { label: "Scope & usefulness", live: "Checking scope and usefulness", group: "verify" },
  direct_regeneration: { label: "Direct regeneration", live: "Revising the direct answer", group: "direct" },
  switch_to_retrieval: { label: "Switch to retrieval", live: "Switching to repository retrieval", group: "decide" },
  retrieval_planner: { label: "Retrieval planning", live: "Planning retrieval", group: "retrieve" },
  retrieval_execution: { label: "Hybrid + tool retrieval", live: "Searching repository", group: "retrieve" },
  evidence_merger: { label: "Evidence merging", live: "Merging evidence", group: "retrieve" },
  relevance_grader: { label: "ISREL relevance", live: "Evaluating evidence relevance", group: "grade" },
  evidence_sufficiency: { label: "Evidence sufficiency", live: "Checking evidence sufficiency", group: "grade" },
  query_rewriter: { label: "Query rewriting", live: "Rewriting search queries", group: "retrieve" },
  generation: { label: "Grounded generation", live: "Generating candidate answer", group: "generate" },
  grounding_grader: { label: "ISSUP grounding", live: "Verifying grounding", group: "verify" },
  regenerate: { label: "Regeneration", live: "Regenerating answer", group: "generate" },
  usefulness_grader: { label: "ISUSE usefulness", live: "Evaluating usefulness", group: "verify" },
  insufficient_evidence: { label: "Insufficient evidence", live: "Preparing insufficient-evidence response", group: "end" },
  finalize: { label: "Finalization", live: "Finalizing response", group: "end" },
};
export const nodeLabel = (n: string) => NODE_META[n]?.label ?? n.replace(/_/g, " ");
export const nodeLive = (n: string) => NODE_META[n]?.live ?? n.replace(/_/g, " ");

export type AnswerKind = "general" | "grounded" | "partial" | "insufficient" | "failed" | "unverified";

/** Classify an answer from the backend's own recorded labels (never inferred from the text). */
export function answerKind(r: { retrieval_required: boolean | null; grounding_label: string | null; final_status: string | null } | null, messageStatus?: string): AnswerKind {
  // finalize.py statuses: answered | partial | insufficient_evidence; runner: error; validate_input: rejected.
  if (messageStatus === "ERROR" || r?.final_status === "error" || r?.final_status === "rejected") return "failed";
  if (!r) return "unverified";
  if (r.final_status === "insufficient_evidence") return "insufficient";
  if (!r.retrieval_required) return "general";
  if (r.final_status === "partial") return "partial";
  if (r.grounding_label === "FULLY_SUPPORTED") return "grounded";
  if (r.grounding_label === "PARTIALLY_SUPPORTED") return "partial";
  if (r.grounding_label === "UNSUPPORTED") return "insufficient";
  return "unverified";
}

export const KIND_META: Record<AnswerKind, { label: string; tone: "success" | "warning" | "danger" | "info" | "neutral" | "violet"; help: string }> = {
  general: { label: "General knowledge", tone: "info", help: "No repository retrieval was needed; answered from the model's general knowledge. No repository citations." },
  grounded: { label: "Repository-grounded", tone: "success", help: "Every material claim was judged supported by cited evidence (ISSUP fully supported)." },
  partial: { label: "Partially supported", tone: "warning", help: "Some claims could not be fully established from the evidence. Check the reflection report." },
  insufficient: { label: "Insufficient evidence", tone: "warning", help: "The repository evidence did not establish an answer within the retry limits." },
  failed: { label: "Failed", tone: "danger", help: "The workflow failed; no verified answer was produced." },
  unverified: { label: "Not verified", tone: "neutral", help: "No verification result is recorded for this answer." },
};
