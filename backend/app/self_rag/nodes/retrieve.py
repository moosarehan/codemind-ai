"""Nodes 6 + 7 - hybrid retrieval and specialized read-only tools, executed concurrently.

Only the tools named in the plan run. The model never gets terminal or filesystem access: every
tool is a bounded, scope-checked read (Qdrant with mandatory filters, SQLite indexes, blob reads).
"""
from __future__ import annotations

import asyncio
import time

from langchain_core.runnables import RunnableConfig

from app.retrieval import history_search
from app.retrieval.dependency_search import dependency_evidence
from app.retrieval.hybrid import RetrievalScope, search
from app.retrieval.repo_stats import repository_statistics
from app.retrieval.symbol_search import read_file_range, read_file_segments, symbol_evidence

from .base import event, services, traced

FILE_READ_LINES = 160


def scope_of(state: dict) -> RetrievalScope:
    return RetrievalScope(state["workspace_id"], state["repository_id"], state["snapshot_id"], state["collection"])


@traced("retrieval_execution")
async def retrieval_execution(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    plan = state.get("retrieval_plan") or {}
    scope = scope_of(state)
    run_id = state.get("run_id")
    stats = dict(state.get("retrieval_stats") or {"qdrant_queries": 0, "tool_calls": {}, "retrieved_total": 0})
    calls: dict[str, int] = dict(stats.get("tool_calls") or {})
    tasks: list[tuple[str, asyncio.Future]] = []

    def add(tool: str, coro):
        calls[tool] = calls.get(tool, 0) + 1
        tasks.append((tool, coro))

    qdrant = 0
    for h in plan.get("hybrid_queries", []):
        add("hybrid_search", search(h["query"], scope, source_types=h.get("source_types") or None,
                                    path_prefix=h.get("path_prefix"), tracker=svc.tracker, run_id=run_id))
        qdrant += 1
    for sym in plan.get("symbols", []):
        add("symbol_lookup", asyncio.to_thread(symbol_evidence, scope, sym))
    deps = set(plan.get("dependency_analysis") or [])
    if deps:
        for sym in plan.get("symbols", [])[:4 if deps == {"tests"} else 2]:
            add("dependency_graph", asyncio.to_thread(dependency_evidence, scope, sym, deps))
    if plan.get("git_history"):
        paths = plan.get("file_paths") or []
        for gq in plan.get("git_queries", [])[:2]:
            add("git_search", history_search.search_commits(scope, gq, paths=paths, symbols=plan.get("symbols"),
                                                            tracker=svc.tracker, run_id=run_id))
            qdrant += 1
        for sha in plan.get("commit_shas", []):
            add("commit_diff", asyncio.to_thread(history_search.commit_diff, scope, sha))
        if plan.get("latest_commits"):
            add("git_latest", asyncio.to_thread(history_search.latest_commits, scope, 2))
    if plan.get("issues"):
        for iq in plan.get("issue_queries", [])[:2]:
            add("issue_search", history_search.search_issues(scope, iq, tracker=svc.tracker, run_id=run_id))
            qdrant += 1
    if plan.get("repository_stats"):
        opts = state.get("options") or {}
        add("repository_stats", asyncio.to_thread(repository_statistics, scope, not opts.get("disable_git_tools")))
    whole = list(plan.get("whole_files") or [])
    for p in whole:
        add("read_whole_file", asyncio.to_thread(read_file_segments, scope, p))
    for p in plan.get("file_paths", []):
        if p in whole:
            continue
        add("read_file_range", asyncio.to_thread(read_file_range, scope, p, 1, FILE_READ_LINES))
    for r in plan.get("file_ranges", []):
        add("read_file_range", asyncio.to_thread(read_file_range, scope, r["path"], r["start_line"], r["end_line"]))

    results = await asyncio.gather(*(c for _, c in tasks), return_exceptions=True)
    retrieved, dep_res, git_res, issue_res, errors = [], [], [], [], []
    for (tool, _), res in zip(tasks, results):
        if isinstance(res, Exception):
            errors.append(f"{tool}: {type(res).__name__}: {str(res)[:200]}")
            continue
        items = res if isinstance(res, list) else ([res] if res is not None else [])
        for ev in items:
            d = ev.model_dump()
            d["metadata"]["tool"] = tool
            retrieved.append(d)
            if tool == "dependency_graph":
                dep_res.append(d)
            elif tool in ("git_search", "commit_diff", "git_latest"):
                git_res.append(d)
            elif tool == "issue_search":
                issue_res.append(d)
    if errors and not retrieved:
        # Provider/Qdrant failures must surface, not silently produce an evidence-free answer.
        from app.integrations.model_provider import ProviderError

        if any("ProviderAuthError" in e or "ProviderQuotaError" in e for e in errors):
            raise ProviderError("; ".join(errors))
    stats.update(qdrant_queries=stats.get("qdrant_queries", 0) + qdrant, tool_calls=calls,
                 retrieved_total=stats.get("retrieved_total", 0) + len(retrieved))
    summary = f"Retrieved {len(retrieved)} candidates via {', '.join(sorted({t for t, _ in tasks})) or 'no tools'}"
    return {"retrieved_documents": retrieved, "dependency_results": dep_res, "git_results": git_res,
            "issue_results": issue_res, "retrieval_stats": stats,
            "errors": list(state.get("errors") or []) + errors,
            **event(state, "retrieval_execution", summary + (f" ({len(errors)} tool errors)" if errors else ""),
                    {"tool_calls": {t: sum(1 for x, _ in tasks if x == t) for t, _ in tasks}, "count": len(retrieved),
                     "qdrant_queries": qdrant, "errors": errors}, started=t0)}
