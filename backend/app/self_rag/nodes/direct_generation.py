"""Node 4 - direct generation (no retrieval) and its revision node."""
from __future__ import annotations

import re
import time

from langchain_core.runnables import RunnableConfig

from app.self_rag.prompts import direct_answer as P

from .base import answer_text, event, services, traced

_CITE = re.compile(r"\[E\d+\]")


@traced("direct_generation")
async def direct_generation(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    history = list(state.get("messages") or [])[:-1][-4:]
    text = await answer_text(svc, P.build(state["standalone_question"], history, state.get("repository_name", "")), node="direct_generation", attempt=state.get("generation_attempts", 0) + 1)
    text = _CITE.sub("", text).strip()  # no repository citations without repository evidence
    return {"candidate_answer": text, "generation_attempts": state.get("generation_attempts", 0) + 1,
            **event(state, "direct_generation", "Answered from general knowledge (no repository retrieval).",
                    {"chars": len(text), "prompt": P.VERSION}, started=t0)}


@traced("direct_regeneration")
async def direct_regeneration(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    fb = state.get("reflection_feedback") or ""
    history = list(state.get("messages") or [])[:-1][-4:]
    text = await answer_text(svc, P.build(state["standalone_question"], history, state.get("repository_name", ""),
                                      feedback=fb, previous=state.get("candidate_answer", "")), node="direct_regeneration", attempt=state.get("generation_attempts", 0) + 1)
    text = _CITE.sub("", text).strip()
    return {"candidate_answer": text, "generation_attempts": state.get("generation_attempts", 0) + 1,
            **event(state, "direct_regeneration", "Revised the direct answer using usefulness feedback.",
                    {"feedback": fb[:300]}, started=t0)}
