"""Conditional edge routing. Every retry path checks its counter and every branch has a terminal route.

Counters: retrieval_attempts counts query rewrites (retrieval retries); generation_attempts counts
answer generations including the first, so the number of *re*-generations is attempts - 1.
A wall-clock deadline is checked on every conditional edge as an additional termination guarantee.
"""
from __future__ import annotations

import time

from app.core.config import get_settings


def _timed_out(state: dict) -> bool:
    return time.time() > (state.get("deadline") or float("inf"))


def _can_retrieve_again(state: dict) -> bool:
    return state.get("retrieval_attempts", 0) < state["maximum_retries"]["retrieval"]


def _can_regenerate(state: dict) -> bool:
    return state.get("generation_attempts", 0) - 1 < state["maximum_retries"]["generation"]


def after_validate(state: dict) -> str:
    return "finalize" if state.get("final_status") == "rejected" else "contextualize_question"


def after_decision(state: dict) -> str:
    return "retrieval_planner" if state.get("retrieval_required") else "direct_generation"


def after_scope_check(state: dict) -> str:
    """Direct route: sufficient -> finalize; needs evidence -> planner; needs revision -> regenerate; else limit."""
    if _timed_out(state):
        return "insufficient_evidence"
    res = state.get("usefulness_result") or {}
    if res.get("needs_repository_evidence") and _can_retrieve_again(state):
        return "switch_to_retrieval"
    if (state.get("usefulness_score") or 0) >= get_settings().usefulness_threshold and not res.get("needs_repository_evidence"):
        return "finalize"
    if _can_regenerate(state):
        return "direct_regeneration"
    return "insufficient_evidence"


def after_sufficiency(state: dict) -> str:
    if _timed_out(state):
        return "generation" if state.get("relevant_documents") else "insufficient_evidence"
    status = (state.get("sufficiency") or {}).get("status")
    if status == "SUFFICIENT":
        return "generation"
    suff = state.get("sufficiency") or {}
    if (status == "PARTIAL" and get_settings().partial_evidence_generates and len(state.get("relevant_documents") or []) >= 2
            and not suff.get("deterministic_missing_sources")):
        # Every required source type is covered and several relevant items exist: generate now and let ISSUP
        # decide whether more evidence is needed, instead of spending a full retrieval round up front.
        return "generation"
    if _can_retrieve_again(state):
        return "query_rewriter"
    if status == "PARTIAL" and state.get("relevant_documents"):
        return "generation"
    return "insufficient_evidence"


def after_grounding(state: dict) -> str:
    g = state.get("grounding_result") or {}
    if g.get("overall") == "FULLY_SUPPORTED":
        return "usefulness_grader"
    if _timed_out(state):
        return "insufficient_evidence"
    if g.get("needs_more_evidence") and _can_retrieve_again(state):
        return "query_rewriter"
    if _can_regenerate(state):
        return "regenerate"
    return "insufficient_evidence"


def after_usefulness(state: dict) -> str:
    if (state.get("usefulness_score") or 0) >= get_settings().usefulness_threshold or _timed_out(state):
        return "finalize"
    res = state.get("usefulness_result") or {}
    if res.get("needs_more_evidence") and _can_retrieve_again(state):
        return "query_rewriter"
    if _can_regenerate(state):
        return "regenerate"
    return "finalize"  # grounded answer below the usefulness threshold: finalized with a limitation note
