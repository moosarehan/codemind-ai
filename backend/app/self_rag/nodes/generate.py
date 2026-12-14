"""Node 12 - evidence-grounded generation (cites evidence ids; never free-form paths)."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig

from app.self_rag.prompts import grounded_answer as P

from .base import answer_text, evidence_token_budget, event, services, traced


def generation_evidence(state: dict, budget: int) -> list[dict]:
    return evidence_token_budget(list(state.get("relevant_documents") or []), budget)


@traced("generation")
async def generation(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    ev = generation_evidence(state, svc.settings.max_evidence_context_tokens)
    suff = state.get("sufficiency") or {}
    partial = suff.get("status") != "SUFFICIENT"
    history = list(state.get("messages") or [])[:-1][-4:]
    text = await answer_text(svc, P.build(state["standalone_question"], ev, history, state.get("repository_name", ""),
                                      partial=partial, missing=suff.get("missing_information")), node="generation", attempt=state.get("generation_attempts", 0) + 1)
    return {"candidate_answer": text.strip(), "generation_attempts": state.get("generation_attempts", 0) + 1,
            **event(state, "generation",
                    f"Generated a {'partial ' if partial else ''}answer from {len(ev)} evidence items.",
                    {"evidence_ids": [e["evidence_id"] for e in ev], "partial": partial, "prompt": P.VERSION}, started=t0)}
