"""Node 5 - retrieval planner (LLM plan + deterministic augmentation from the decision and indexes)."""
from __future__ import annotations

import re
import time

from langchain_core.runnables import RunnableConfig
from sqlalchemy import select

from app.database.models import Repository, RepositoryFile
from app.database.session import session_scope
from app.retrieval.symbol_search import find_symbols
from app.self_rag.prompts import planning as P
from app.self_rag.schemas import RetrievalPlan

from .base import event, identifiers_in, paths_in, services, traced

_SHA = re.compile(r"\b[0-9a-f]{7,40}\b")
# Counting / aggregate questions that no single chunk can answer -> repository statistics tool.
_STATS = re.compile(r"\b(how many|number of|count of|total (number|count)|contributors?|who (contributed|wrote|committed|authored)"
                    r"|most (commits|active)|top (contributors?|authors?)|(which|what) (programming )?languages?|languages? (are|is) used"
                    r"|first commit|oldest commit|initial commit|date range|how (old|long))\b", re.I)
# "Explain/describe/what does <file> do" -> read the whole named file, not just its first lines.
_FILE_EXPLAIN = re.compile(r"\b(explain|describe|summari[sz]e|walk (me )?through|overview of|what (does|is in|is)|how does|"
                           r"tell me about|break down|go through|review)\b", re.I)
# Whole-repository overview questions: summary-level coverage is sufficient.
_OVERVIEW = re.compile(r"\b((complete|overall|high[- ]level|whole|entire|full|system|project|software) architecture|"
                       r"architecture (of|overview)|overview of (the|this) (project|repo|repository|codebase|system)|"
                       r"how is (the|this) (project|repo|repository|codebase) (structured|organi[sz]ed)|"
                       r"explain (the|this) (whole|entire|complete)? ?(project|repo|repository|codebase|system)|"
                       r"what does (the|this) (project|repo|repository|codebase|app|application) do)\b", re.I)
_LATEST = re.compile(r"\b(latest|last|most recent|recent)\s+(indexed\s+)?(commit|change|changes)\b", re.I)


def _existing_paths(snapshot_id: str, candidates: list[str]) -> list[str]:
    out = []
    with session_scope() as db:
        for c in candidates:
            c = c.strip("`'\"")
            row = db.scalar(select(RepositoryFile.path).where(RepositoryFile.snapshot_id == snapshot_id,
                                                              RepositoryFile.path.like(f"%{c}")).limit(1))
            if row and row not in out:
                out.append(row)
    return out


@traced("retrieval_planner")
async def retrieval_planner(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    q = state["standalone_question"]
    decision = state.get("retrieval_decision") or {}
    opts = state.get("options") or {}
    prev = state.get("retrieval_plan") or {}
    with session_scope() as db:
        repo = db.get(Repository, state["repository_id"])
        has_git = bool(repo and repo.git_history_available)
    mentioned_paths = _existing_paths(state["snapshot_id"], paths_in(q))
    tools_note = ""
    if opts.get("disable_dependency_tools"):
        tools_note += "(dependency_analysis is DISABLED for this run)\n"
    if opts.get("disable_git_tools") or not has_git:
        tools_note += "(git history tools are UNAVAILABLE: no Git history for this repository)\n" if not has_git else \
            "(git history tools are DISABLED for this run)\n"
    if prev.get("source") == "rewrite":
        # Retry after query rewriting: the rewritten requests become the plan (no extra planning call).
        plan = RetrievalPlan(hybrid_queries=prev.get("hybrid_queries", []), symbols=prev.get("symbols", []),
                             dependency_analysis=prev.get("dependency_analysis", []),
                             git_history=prev.get("use_git_history", False), git_queries=prev.get("git_queries", []),
                             issues=prev.get("use_issues", False), file_paths=prev.get("file_paths", []),
                             rationale="Rewritten queries: " + (prev.get("rationale") or ""))
        source = "rewrite"
    else:
        try:
            plan = await svc.llm.structured(
                P.build(q, {k: decision.get(k) for k in ("decision", "intent", "required_sources", "search_queries")},
                        state.get("repository_name", ""), tools_note,
                        f"Files mentioned and found in the repository: {mentioned_paths}" if mentioned_paths else ""),
                RetrievalPlan, node="retrieval_planner", tracker=svc.tracker, max_tokens=800)
        except Exception:
            plan = RetrievalPlan(hybrid_queries=[{"query": x} for x in (decision.get("search_queries") or [q])],
                                 rationale="Planner output invalid; using decision queries.")
        source = "planner"
    # ---- deterministic augmentation
    hq = [h.model_dump() for h in plan.hybrid_queries]
    if not hq:
        hq = [{"query": x, "source_types": [], "path_prefix": None} for x in (decision.get("search_queries") or [q])[:2]]
    if source == "planner" and all(h["query"] != q for h in hq):
        hq.append({"query": q, "source_types": [], "path_prefix": None})
    symbols = list(plan.symbols)
    for ident in identifiers_in(q):
        if ident not in symbols and find_symbols(state["snapshot_id"], ident, limit=1):
            symbols.append(ident)
    # validate symbols exist; keep only real ones (no invented identifiers)
    symbols = [s for s in symbols if find_symbols(state["snapshot_id"], s, limit=1)][:5]
    d = decision.get("decision")
    srcs = set(decision.get("required_sources") or [])
    deps = list(plan.dependency_analysis)
    if (d == "RETRIEVE_DEPENDENCIES" or "DEPENDENCIES" in srcs) and not deps:
        deps = ["callers", "impact", "tests"]
    if (d == "RETRIEVE_TESTS" or "TEST" in srcs) and "tests" not in deps:
        deps.append("tests")
        if not any("TEST" in (h.get("source_types") or []) for h in hq):
            hq.append({"query": q, "source_types": ["TEST"], "path_prefix": None})
    git = plan.git_history or d == "RETRIEVE_GIT_HISTORY" or "GIT_HISTORY" in srcs or bool(_SHA.search(q))
    issues = plan.issues or d == "RETRIEVE_ISSUES" or "ISSUE" in srcs or "PULL_REQUEST" in srcs
    if opts.get("disable_dependency_tools"):
        deps = []
    if opts.get("disable_git_tools") or not has_git:
        git = False
    if d == "MULTI_SOURCE_RETRIEVAL" and "DOCUMENTATION" in srcs and not any("DOCUMENTATION" in (h.get("source_types") or []) for h in hq):
        hq.append({"query": q, "source_types": ["DOCUMENTATION"], "path_prefix": None})
    # Follow-ups about tests/impact ("which tests cover it?"): reuse symbols named in the previous answer.
    if state.get("standalone_question") != state.get("original_question") and (
            d in ("RETRIEVE_TESTS", "RETRIEVE_DEPENDENCIES") or "TEST" in srcs or "DEPENDENCIES" in srcs):
        prev_ai = next((m for m in reversed(list(state.get("messages") or [])[:-1]) if getattr(m, "type", "") == "ai"), None)
        if prev_ai is not None:
            for ident in identifiers_in(str(prev_ai.content)):
                if len(symbols) >= 5:
                    break
                found = [x for x in find_symbols(state["snapshot_id"], ident, limit=2)
                         if x.symbol_type in ("function", "method", "class") and not x.is_test]
                if found and ident not in symbols:
                    symbols.append(ident)
            if symbols and not deps and not opts.get("disable_dependency_tools"):
                deps = ["tests"]
    # Code/doc questions search the current snapshot's files; history and issue chunks are only
    # searched when the decision asks for them (avoids citing old diffs as current behaviour).
    file_types = ["SOURCE_CODE", "TEST", "DOCUMENTATION", "CONFIGURATION", "API_SPECIFICATION", "DATABASE_SCHEMA", "MIGRATION"]
    extra = (["GIT_HISTORY"] if git else []) + (["ISSUE", "PULL_REQUEST"] if issues else [])
    for h in hq:
        if not h.get("source_types"):
            h["source_types"] = file_types + extra
    file_paths = list(dict.fromkeys(list(plan.file_paths) + mentioned_paths))
    file_paths = _existing_paths(state["snapshot_id"], file_paths) if file_paths else []
    final = {
        "source": source, "hybrid_queries": hq[:6], "symbols": symbols[:5], "dependency_analysis": deps if symbols else [],
        "git_history": git, "git_queries": (list(plan.git_queries) or [q])[:3] if git else [],
        "commit_shas": list(dict.fromkeys(list(plan.commit_shas) + _SHA.findall(q)))[:3] if git else [],
        "latest_commits": bool(plan.latest_commits or _LATEST.search(q)) and git, "issues": issues,
        "issue_queries": (list(plan.issue_queries) or [q])[:2] if issues else [],
        "file_paths": file_paths[:3], "file_ranges": [r.model_dump() for r in plan.file_ranges][:3],
        "repository_stats": bool(_STATS.search(q)) or bool(prev.get("repository_stats")),
        "whole_files": (mentioned_paths[:2] if mentioned_paths and _FILE_EXPLAIN.search(q) else list(prev.get("whole_files") or [])),
        "overview": bool(_OVERVIEW.search(q)) or bool(prev.get("overview")),
        "rationale": plan.rationale[:300],
        "notes": ([] if has_git else ["Git history is not available for this repository."]),
    }
    if deps and not symbols:
        final["notes"].append("Dependency analysis requested but no matching symbol was found in the index.")
    limitations = list(state.get("limitations") or [])
    if (d == "RETRIEVE_GIT_HISTORY" or "GIT_HISTORY" in srcs) and not has_git:
        msg = "Git history is not available for this repository, so history-based questions cannot be answered from commits."
        if msg not in limitations:
            limitations.append(msg)
    summary = (f"Plan ({source}): {len(final['hybrid_queries'])} search queries"
               + (f", symbols {final['symbols']}" if symbols else "") + (f", dependency {final['dependency_analysis']}" if final['dependency_analysis'] else "")
               + (", git history" if git else "") + (", issues" if issues else "")
               + (f", files {final['file_paths']}" if final["file_paths"] else "")
               + (", repository statistics" if final["repository_stats"] else "")
               + (f", whole files {final['whole_files']}" if final["whole_files"] else "")
               + (", overview scope" if final["overview"] else ""))
    return {"retrieval_plan": final, "limitations": limitations,
            "search_queries": [h["query"] for h in final["hybrid_queries"]],
            **event(state, "retrieval_planner", summary, {**final, "prompt": P.VERSION}, started=t0)}
