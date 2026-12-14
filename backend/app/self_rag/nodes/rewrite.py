"""Node 11 - query rewriting driven by missing-evidence feedback (increments the retrieval counter)."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig

from app.retrieval.symbol_search import find_symbols
from app.self_rag.prompts import rewrite as P
from app.self_rag.schemas import RewrittenQueries

from .base import event, services, traced


@traced("query_rewriter")
async def query_rewriter(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    q = state["standalone_question"]
    suff = state.get("sufficiency") or {}
    grounding = state.get("grounding_result") or {}
    usefulness = state.get("usefulness_result") or {}
    missing = list(suff.get("missing_information") or [])
    missing += [v.get("missing_evidence") for v in grounding.get("verdicts", []) if v.get("missing_evidence")]
    missing += list(usefulness.get("missing_information") or [])
    feedback = " ".join(x for x in (grounding.get("feedback"), usefulness.get("feedback")) if x)
    previous = list(state.get("query_history") or []) + list(state.get("search_queries") or [])
    registry = state.get("evidence_registry") or {}
    paths = sorted({e.get("file_path") for e in registry.values() if e.get("file_path")})
    symbols = sorted({e.get("symbol") for e in registry.values() if e.get("symbol")})
    try:
        rw = await svc.llm.structured(P.build(q, previous, missing[:8], feedback[:800], paths, symbols), RewrittenQueries,
                                      node="query_rewriter", tracker=svc.tracker, max_tokens=700)
    except Exception:
        rw = RewrittenQueries(hybrid_queries=[{"query": f"{q} {' '.join(missing[:2])}"[:300]}],
                              rationale="Rewriter output invalid; broadened the original question.")
    hq = [h.model_dump() for h in rw.hybrid_queries if h.query.strip() and h.query.strip() not in previous]
    if not hq:
        hq = [{"query": (missing[0] if missing else q)[:300], "source_types": [], "path_prefix": None}]
    plan = {"source": "rewrite", "hybrid_queries": hq,
            "symbols": [s for s in rw.symbols if find_symbols(state["snapshot_id"], s, limit=1)],
            "file_paths": rw.file_paths, "use_git_history": rw.use_git_history, "git_queries": rw.git_queries,
            "use_issues": rw.use_issues, "dependency_analysis": rw.dependency_analysis, "rationale": rw.rationale}
    attempts = state.get("retrieval_attempts", 0) + 1
    return {"retrieval_plan": plan, "retrieval_attempts": attempts,
            "query_history": previous + [h["query"] for h in hq],
            **event(state, "query_rewriter",
                    f"Retrieval retry {attempts}/{state['maximum_retries']['retrieval']}: " + "; ".join(h["query"] for h in hq)[:300],
                    {"queries": hq, "symbols": plan["symbols"], "missing": missing[:8], "prompt": P.VERSION}, started=t0)}
