"""Node 8 - evidence merging: dedupe, provenance, stable evidence ids, redundancy limits, parent expansion."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig

from app.retrieval.evidence import Evidence, assign_ids
from app.retrieval.hybrid import expand_context

from .base import event, looks_like_injection, traced
from .retrieve import scope_of

MAX_NEW_PER_ATTEMPT = 16
MAX_PER_FILE = 4
TOOL_PRIORITY = {"dependency_graph": 0, "symbol_lookup": 1, "read_file_range": 1, "commit_diff": 2, "git_latest": 2,
                 "git_search": 3, "issue_search": 3, "hybrid_search": 4}


@traced("evidence_merger")
async def evidence_merger(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    registry: dict[str, dict] = dict(state.get("evidence_registry") or {})
    raw = [Evidence(**d) for d in state.get("retrieved_documents") or []]
    # Snapshot consistency (defence in depth): drop anything not from the pinned snapshot.
    raw = [e for e in raw if e.snapshot_id in (None, state["snapshot_id"])]
    raw.sort(key=lambda e: (TOOL_PRIORITY.get(e.metadata.get("tool", ""), 5), e.rank or 0))
    # Parent-context expansion for precise method/segment hits.
    scope = scope_of(state)
    expanded: list[Evidence] = []
    for e in raw[:6]:
        if e.metadata.get("chunk_kind") in ("method", "function_segment", "method_segment") and e.metadata.get("parent_chunk_id"):
            for p in expand_context(scope, e, neighbors=0):
                p.metadata["tool"] = "parent_expansion"
                expanded.append(p)
    # Whole-file reads ("explain <file>") go first and are exempt from the per-file cap; other chunks of those files
    # would only duplicate lines already present, so they are skipped.
    whole = [e for e in raw if e.retrieval_method == "whole_file"]
    whole_paths = {e.file_path for e in whole}
    candidates = whole + [e for e in raw + expanded if e.retrieval_method != "whole_file" and e.file_path not in whole_paths]
    per_file: dict[str, int] = {}
    for d in registry.values():
        if d.get("file_path"):
            per_file[d["file_path"]] = per_file.get(d["file_path"], 0) + 1
    limited: list[Evidence] = []
    seen = set()
    for e in candidates:
        if e.dedupe_key in seen:
            continue
        seen.add(e.dedupe_key)
        if e.file_path and e.source_type not in ("GIT_HISTORY", "DEPENDENCY") and e.retrieval_method != "whole_file":
            if per_file.get(e.file_path, 0) >= MAX_PER_FILE:
                continue
            per_file[e.file_path] = per_file.get(e.file_path, 0) + 1
        if looks_like_injection(e.content):
            e.metadata["possible_prompt_injection"] = True
        limited.append(e)
    n_whole = sum(1 for e in limited if e.retrieval_method == "whole_file")
    new = assign_ids(limited, registry)[:MAX_NEW_PER_ATTEMPT + n_whole]
    for e in new:
        registry[e.evidence_id] = e.model_dump()
    flagged = sum(1 for e in new if e.metadata.get("possible_prompt_injection"))
    summary = (f"Merged {len(raw)} retrieved (+{len(expanded)} parent expansions) into {len(new)} new evidence items; "
               f"registry now {len(registry)}." + (f" {flagged} item(s) contain instruction-like text and are treated "
                                                    "strictly as data." if flagged else ""))
    return {"evidence_registry": registry, "retrieved_documents": [e.model_dump() for e in new],
            **event(state, "evidence_merger", summary, {"new_ids": [e.evidence_id for e in new], "injection_flags": flagged},
                    started=t0)}
