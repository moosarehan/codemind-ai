"""Node 10 - evidence sufficiency evaluation (LLM judgement + deterministic coverage checks)."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig

from app.self_rag.prompts import sufficiency as P
from app.self_rag.schemas import SufficiencyResult

from .base import evidence_token_budget, event, services, traced

# REPOSITORY_STATS (aggregate counts from the index) satisfies history/code coverage for counting questions only;
# it is retrieved only when the planner detects such a question.
SOURCE_MAP = {"SOURCE_CODE": {"SOURCE_CODE", "DEPENDENCY", "REPOSITORY_STATS"}, "TEST": {"TEST"}, "GIT_HISTORY": {"GIT_HISTORY", "REPOSITORY_STATS"},
              "ISSUE": {"ISSUE", "PULL_REQUEST"}, "PULL_REQUEST": {"PULL_REQUEST", "ISSUE"},
              "DOCUMENTATION": {"DOCUMENTATION", "API_SPECIFICATION"}, "DEPENDENCIES": {"DEPENDENCY"},
              "CONFIGURATION": {"CONFIGURATION"}, "API_SPECIFICATION": {"API_SPECIFICATION", "DOCUMENTATION", "SOURCE_CODE"}}


@traced("evidence_sufficiency")
async def evidence_sufficiency(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    q = state["standalone_question"]
    relevant = list(state.get("relevant_documents") or [])
    decision = state.get("retrieval_decision") or {}
    plan = state.get("retrieval_plan") or {}
    # deterministic checks
    present = {e["source_type"] for e in relevant}
    missing_sources = []
    for src in decision.get("required_sources") or []:
        if src == "GIT_HISTORY" and not plan.get("git_history"):
            continue  # unavailable/disabled: reported as a limitation, not retried
        if src == "DEPENDENCIES" and not plan.get("dependency_analysis"):
            continue
        if not (SOURCE_MAP.get(src, {src}) & present):
            missing_sources.append(src)
    inconsistent = [e["evidence_id"] for e in relevant if e.get("snapshot_id") not in (None, state["snapshot_id"])]
    if not relevant:
        res = SufficiencyResult(status="INSUFFICIENT", sufficient=False, missing_information=[f"Any evidence answering: {q}"],
                                missing_sources=[s for s in missing_sources if s in SOURCE_MAP],
                                reason="No relevant evidence was found.")
    else:
        notes = (f"Deterministic check - required source types not yet covered: {missing_sources}" if missing_sources else
                 "Deterministic check - all required source types are represented.")
        if plan.get("overview"):
            notes += ("\nScope: this is a repository OVERVIEW question. Evidence is SUFFICIENT when the main components, "
                      "their responsibilities and how they connect are covered. Full implementations of individual "
                      "functions are NOT required; do not list them as missing information.")
        whole = [e for e in relevant if e.get("retrieval_method") == "whole_file"]
        if whole:
            files = sorted({e["file_path"] for e in whole})
            trunc = [e["file_path"] for e in whole if (e.get("metadata") or {}).get("truncated")]
            notes += (f"\nThe complete content of {files} is included as consecutive line-range segments"
                      + (f" (truncated after 600 lines: {trunc})" if trunc else "")
                      + ". Do not list code from these files as missing.")
        try:
            res = await svc.llm.structured(
                P.build(q, decision, evidence_token_budget(relevant, svc.settings.max_evidence_context_tokens // 2), notes),
                SufficiencyResult, node="evidence_sufficiency", tracker=svc.tracker, max_tokens=700)
        except Exception:
            res = SufficiencyResult(status="PARTIAL", sufficient=False, missing_information=[],
                                    reason="Sufficiency grader output invalid; treating evidence as partial.")
        if res.sufficient and res.status != "SUFFICIENT":
            res.status = "SUFFICIENT" if res.status == "PARTIAL" and not res.missing_information else res.status
            res.sufficient = res.status == "SUFFICIENT"
    if inconsistent:
        res.contradictions.append(f"Evidence from another snapshot was excluded: {inconsistent}")
    out = res.model_dump()
    out["deterministic_missing_sources"] = missing_sources
    summary = f"Sufficiency: {res.status}. {res.reason[:200]}" + (
        f" Missing: {'; '.join(res.missing_information[:3])}" if res.missing_information else "")
    return {"sufficiency": out, **event(state, "evidence_sufficiency", summary, {**out, "prompt": P.VERSION}, started=t0)}
