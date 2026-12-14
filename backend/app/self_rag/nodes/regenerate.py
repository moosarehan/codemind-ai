"""Node 14 - answer regeneration from grounding/usefulness feedback (not a repeat of the original prompt)."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig

from app.self_rag.prompts import regeneration as P

from .base import answer_text, evidence_token_budget, event, services, traced


@traced("regenerate")
async def regenerate(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    ev = evidence_token_budget(list(state.get("relevant_documents") or []), svc.settings.max_evidence_context_tokens)
    problems = [c for c in (state.get("answer_claims") or []) if c.get("status") in ("UNSUPPORTED", "CONTRADICTED", "PARTIALLY_SUPPORTED")]
    det = (state.get("grounding_result") or {}).get("deterministic") or {}
    if det.get("invalid_citations"):
        problems.append({"text": f"Citations {det['invalid_citations']} do not refer to provided evidence", "status": "INVALID_CITATION"})
    if det.get("unknown_paths"):
        problems.append({"text": f"Paths {det['unknown_paths']} do not exist in the repository", "status": "UNSUPPORTED"})
    usefulness = state.get("usefulness_result") or {}
    feedback = " ".join(x for x in ((state.get("grounding_result") or {}).get("feedback"), usefulness.get("feedback")) if x)
    text = await answer_text(svc, P.build(state["standalone_question"], state.get("candidate_answer", ""), ev, problems,
                                      feedback[:1500], state.get("repository_name", "")), node="regenerate", attempt=state.get("generation_attempts", 0) + 1)
    attempts = state.get("generation_attempts", 0) + 1
    return {"candidate_answer": text.strip(), "generation_attempts": attempts,
            **event(state, "regenerate",
                    f"Regeneration {attempts - 1}/{state['maximum_retries']['generation']}: revised {len(problems)} flagged claim(s).",
                    {"problems": problems[:10], "feedback": feedback[:400], "prompt": P.VERSION}, started=t0)}
