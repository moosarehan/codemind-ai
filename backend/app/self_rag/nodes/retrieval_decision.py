"""Node 3 - RETRIEVE reflection with deterministic safeguards.

Repository-specific questions can never bypass retrieval merely because the model reports high
confidence: if the question references the repository (phrases, file paths or identifiers present
in the symbol index) or the model's confidence is below the threshold, retrieval is forced.
"""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig
from sqlalchemy import func, or_, select

from app.database.models import RepositoryFile, Symbol
from app.database.session import session_scope
from app.self_rag.prompts import retrieval_decision as P
from app.self_rag.schemas import RetrievalDecision

from .base import event, repository_reference_detected, services, traced

DECISION_SOURCES = {
    "RETRIEVE_CODE": ["SOURCE_CODE"], "RETRIEVE_DOCUMENTATION": ["DOCUMENTATION", "API_SPECIFICATION"],
    "RETRIEVE_GIT_HISTORY": ["GIT_HISTORY"], "RETRIEVE_ISSUES": ["ISSUE", "PULL_REQUEST"], "RETRIEVE_TESTS": ["TEST", "SOURCE_CODE"],
    "RETRIEVE_DEPENDENCIES": ["SOURCE_CODE", "DEPENDENCIES"], "MULTI_SOURCE_RETRIEVAL": ["SOURCE_CODE", "DOCUMENTATION"],
}


def _symbol_checker(snapshot_id: str):
    def known(name: str) -> bool:
        name = name.strip()
        if len(name) < 3:
            return False
        with session_scope() as db:
            hit = db.scalar(select(func.count()).select_from(Symbol).where(
                Symbol.snapshot_id == snapshot_id, or_(Symbol.name == name, Symbol.qualified_name == name)))
            if hit:
                return True
            return bool(db.scalar(select(func.count()).select_from(RepositoryFile).where(
                RepositoryFile.snapshot_id == snapshot_id, RepositoryFile.path.like(f"%{name}%"))))
    return known


@traced("retrieval_decision")
async def retrieval_decision(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    q = state["standalone_question"]
    opts = state.get("options") or {}
    forced_mode = opts.get("force_retrieval")  # used by the traditional-RAG baseline / tests
    hint = f"(Conversation summary: {state.get('conversation_summary')})\n" if state.get("conversation_summary") else ""
    try:
        d = await svc.llm.structured(P.build(q, state.get("repository_name", ""), hint), RetrievalDecision,
                                     node="retrieval_decision", tracker=svc.tracker, max_tokens=500)
        decision = d.model_dump()
    except Exception as exc:  # invalid output after bounded retries -> safe fallback: retrieve
        decision = {"retrieval_required": True, "decision": "MULTI_SOURCE_RETRIEVAL", "intent": "CODEBASE_ANALYSIS",
                    "required_sources": ["SOURCE_CODE", "DOCUMENTATION"], "search_queries": [q], "confidence": 0.0,
                    "decision_reason": f"Decision model output invalid ({type(exc).__name__}); defaulting to retrieval."}
    overrides = []
    referenced, why = repository_reference_detected(q, _symbol_checker(state["snapshot_id"]))
    if not decision["retrieval_required"]:
        if referenced:
            overrides.append(f"Safeguard: retrieval forced because the {why}.")
        elif decision["confidence"] < svc.settings.retrieval_decision_min_confidence:
            overrides.append(f"Safeguard: retrieval forced because model confidence {decision['confidence']:.2f} is below "
                             f"{svc.settings.retrieval_decision_min_confidence}.")
        elif forced_mode:
            overrides.append("Retrieval forced by run options.")
        if overrides:
            decision["retrieval_required"] = True
            if decision["decision"] == "NO_RETRIEVAL":
                decision["decision"] = "RETRIEVE_CODE"
            if decision["intent"] == "GENERAL_PROGRAMMING":
                decision["intent"] = "CODEBASE_ANALYSIS"
    if decision["retrieval_required"] and decision["decision"] == "NO_RETRIEVAL":
        decision["decision"] = "RETRIEVE_CODE"
    if not decision["retrieval_required"]:
        decision["decision"] = "NO_RETRIEVAL"
        decision["required_sources"] = []
    if decision["retrieval_required"] and not decision["required_sources"]:
        decision["required_sources"] = DECISION_SOURCES.get(decision["decision"], ["SOURCE_CODE"])
    if decision["retrieval_required"] and not decision["search_queries"]:
        decision["search_queries"] = [q]
    decision["safeguard_overrides"] = overrides
    summary = (f"{decision['decision']} (intent {decision['intent']}, confidence {decision['confidence']:.2f}): "
               f"{decision['decision_reason']}" + (f" {' '.join(overrides)}" if overrides else ""))
    return {"retrieval_required": decision["retrieval_required"], "retrieval_decision": decision,
            "retrieval_intent": decision["intent"], "retrieval_sources": decision["required_sources"],
            "search_queries": decision["search_queries"],
            **event(state, "retrieval_decision", summary, {**decision, "prompt": P.VERSION}, started=t0)}
