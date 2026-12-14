"""Node 9 - ISREL: batched relevance grading of new evidence."""
from __future__ import annotations

import asyncio
import time

from langchain_core.runnables import RunnableConfig

from app.self_rag.prompts import relevance as P
from app.self_rag.schemas import RelevanceGrades

from .base import event, services, traced

BATCH = 8


@traced("relevance_grader")
async def relevance_grader(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    svc = services(config)
    q = state["standalone_question"]
    new = list(state.get("retrieved_documents") or [])
    grades: dict[str, dict] = {}
    fallback = False

    async def grade(batch):
        try:
            res = await svc.llm.structured(P.build(q, batch), RelevanceGrades, node="relevance_grader",
                                           tracker=svc.tracker, max_tokens=1500)
            return res.grades
        except Exception:
            return None

    batches = [new[i:i + BATCH] for i in range(0, len(new), BATCH)]
    for batch, res in zip(batches, await asyncio.gather(*(grade(b) for b in batches))):
        ids = {e["evidence_id"] for e in batch}
        if res is None:
            fallback = True
            for e in batch:  # conservative fallback: keep structurally retrieved items as partial
                strong = e["metadata"].get("tool") in ("symbol_lookup", "dependency_graph", "commit_diff", "read_file_range")
                grades[e["evidence_id"]] = {"evidence_id": e["evidence_id"], "label": "PARTIALLY_RELEVANT" if strong or (e.get("rank") or 99) <= 3 else "IRRELEVANT",
                                            "score": 0.5, "explanation": "Grader unavailable; kept by retrieval rank.",
                                            "relevant_sections": []}
            continue
        for g in res:
            if g.evidence_id in ids:
                grades[g.evidence_id] = g.model_dump()
        for e in batch:
            grades.setdefault(e["evidence_id"], {"evidence_id": e["evidence_id"], "label": "IRRELEVANT", "score": 0.0,
                                                 "explanation": "Not graded by the model; rejected conservatively.",
                                                 "relevant_sections": []})
    relevant = list(state.get("relevant_documents") or [])
    rejected = list(state.get("rejected_documents") or [])
    for e in new:
        g = grades[e["evidence_id"]]
        if e.get("retrieval_method") == "whole_file" and g["label"] == "IRRELEVANT":
            # The user asked about this file: every part of it is in scope, even boilerplate such as imports.
            g.update(label="PARTIALLY_RELEVANT", score=max(float(g.get("score") or 0), 0.4),
                     explanation=(g.get("explanation") or "") + " (kept: part of the file the question asks about)")
        e = {**e, "metadata": {**e["metadata"], "relevance": g["label"], "relevance_score": g["score"],
                               "relevance_explanation": g["explanation"]}}
        (rejected if g["label"] == "IRRELEVANT" else relevant).append(e)
    relevant.sort(key=lambda e: (0 if e["metadata"].get("relevance") == "RELEVANT" else 1, -float(e["metadata"].get("relevance_score") or 0)))
    all_grades = list(state.get("relevance_grades") or []) + list(grades.values())
    n_rel = sum(1 for g in grades.values() if g["label"] == "RELEVANT")
    n_part = sum(1 for g in grades.values() if g["label"] == "PARTIALLY_RELEVANT")
    n_irr = sum(1 for g in grades.values() if g["label"] == "IRRELEVANT")
    summary = f"ISREL: {n_rel} relevant, {n_part} partially relevant, {n_irr} irrelevant (of {len(new)} new)."
    if fallback:
        summary += " Grader output invalid for some batches; used conservative rank-based fallback."
    return {"relevant_documents": relevant, "rejected_documents": rejected, "relevance_grades": all_grades,
            **event(state, "relevance_grader", summary, {"grades": list(grades.values()), "prompt": P.VERSION,
                                                          "fallback": fallback}, started=t0)}
