"""Node 2 - conversation contextualization (+ bounded summary of older turns)."""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig

from app.memory.summarizer import maybe_summarize
from app.self_rag.prompts import contextualize as P
from app.self_rag.schemas import ContextualizedQuestion

from .base import event, services, traced

RECENT_MESSAGES = 6


@traced("contextualize_question")
async def contextualize_question(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    question = state["original_question"]
    history = list(state.get("messages") or [])[:-1]  # exclude the current question
    summary = await maybe_summarize(svc, state.get("conversation_summary") or "", history, RECENT_MESSAGES)
    recent = history[-RECENT_MESSAGES:]
    if not recent:
        return {"standalone_question": question, "conversation_summary": summary,
                **event(state, "contextualize_question", "First question in thread; used as-is.", started=t0)}
    try:
        out = await svc.llm.structured(P.build(question, recent, summary, state.get("repository_name", "")),
                                       ContextualizedQuestion, node="contextualize_question", tracker=svc.tracker,
                                       max_tokens=400)
        standalone = out.standalone_question.strip() or question
        follow = out.is_follow_up
    except Exception as exc:  # safe fallback: keep the original question
        standalone, follow = question, False
        return {"standalone_question": standalone, "conversation_summary": summary,
                "errors": list(state.get("errors") or []) + [f"contextualize: {type(exc).__name__}"],
                **event(state, "contextualize_question", "Contextualization failed; using original question.",
                        status="warning", started=t0)}
    return {"standalone_question": standalone, "conversation_summary": summary,
            **event(state, "contextualize_question",
                    f"Follow-up rewritten as: {standalone}" if follow and standalone != question else "Question is standalone.",
                    {"standalone_question": standalone, "is_follow_up": follow, "prompt": P.VERSION}, started=t0)}
