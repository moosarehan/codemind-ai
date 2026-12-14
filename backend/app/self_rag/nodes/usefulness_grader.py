"""Node 15 - ISUSE usefulness grading (also the scope check on the direct route)."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig

from app.self_rag.prompts import usefulness as P
from app.self_rag.schemas import UsefulnessGrade

from .base import event, services, traced


async def _grade(state: dict, config: RunnableConfig, node: str) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    retrieval_used = bool(state.get("retrieval_required"))
    try:
        g = await svc.llm.structured(P.build(state["standalone_question"], state.get("candidate_answer", ""),
                                             retrieval_used, state.get("repository_name", ""),
                                             overview=bool((state.get("retrieval_plan") or {}).get("overview"))),
                                     UsefulnessGrade, node=node, tracker=svc.tracker, max_tokens=700)
        res = g.model_dump()
    except Exception:
        res = {"score": svc.settings.usefulness_threshold, "covers_question": True, "missing_information": [],
               "weaknesses": ["Usefulness grader output invalid; score defaulted to the threshold."], "format_ok": True,
               "needs_more_evidence": False, "needs_repository_evidence": False, "feedback": ""}
    thr = svc.settings.usefulness_threshold
    summary = (f"ISUSE: {res['score']}/5 (threshold {thr})" + (" - needs repository evidence" if res.get("needs_repository_evidence") and not retrieval_used else "")
               + (f". Missing: {'; '.join(res['missing_information'][:2])}" if res["missing_information"] else ""))
    feedback = res.get("feedback") or "; ".join(res.get("missing_information", []) + res.get("weaknesses", []))
    return {"usefulness_score": res["score"], "usefulness_result": res, "reflection_feedback": feedback,
            **event(state, node, summary, {**res, "threshold": thr, "prompt": P.VERSION,
                                           "note": "Automated LLM judgement, not a measured accuracy score."}, started=t0)}


@traced("usefulness_grader")
async def usefulness_grader(state: dict, config: RunnableConfig) -> dict:
    return await _grade(state, config, "usefulness_grader")


@traced("scope_and_usefulness_check")
async def scope_and_usefulness_check(state: dict, config: RunnableConfig) -> dict:
    return await _grade(state, config, "scope_and_usefulness_check")
