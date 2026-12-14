"""Comparable answering modes for evaluation (same NVIDIA generator, embeddings, snapshot, questions).

* llm_only (Baseline A): one generation call, no repository retrieval.
* traditional_rag (Baseline B): always one hybrid retrieval with the same top-k budget, then the same
  grounded-generation prompt as Self-RAG; no adaptive retrieval, no ISREL/ISSUP/ISUSE, no retries.
* self_rag (System C) and ablations (self_rag_no_deps, self_rag_no_git): the full LangGraph workflow.
"""
from __future__ import annotations

import time

from app.core.config import get_settings
from app.integrations.model_provider import UsageTracker, get_provider
from app.retrieval.evidence import assign_ids
from app.retrieval.hybrid import RetrievalScope, search
from app.self_rag.nodes.base import evidence_token_budget
from app.self_rag.nodes.finalize import render_citations
from app.self_rag.prompts import grounded_answer

LLM_ONLY_SYSTEM = ("You are a senior software engineering assistant. The user is asking about the repository '{repo}'. "
                   "You do not have access to its files. Answer as well as you can from general knowledge, and say so "
                   "when the answer depends on repository details you cannot see.")


async def llm_only(question: str, repo_name: str) -> dict:
    t0 = time.perf_counter()
    tracker = UsageTracker()
    text = await get_provider().chat([{"role": "system", "content": LLM_ONLY_SYSTEM.format(repo=repo_name)},
                                      {"role": "user", "content": question}], node="baseline_llm", tracker=tracker)
    return {"answer": text.strip(), "citations": [], "retrieval_used": False, "qdrant_queries": 0, "retrieved": [],
            "relevant": [], "latency_ms": (time.perf_counter() - t0) * 1000, "usage": tracker.summary(), "route": ["llm_only"]}


async def traditional_rag(question: str, repo_name: str, scope: RetrievalScope) -> dict:
    t0 = time.perf_counter()
    tracker = UsageTracker()
    s = get_settings()
    ev = await search(question, scope, top_k=s.final_top_k, tracker=tracker)
    ev = assign_ids(ev, {})
    evd = [e.model_dump() for e in ev]
    used = evidence_token_budget(evd, s.max_evidence_context_tokens)
    text = await get_provider().chat(grounded_answer.build(question, used, [], repo_name), node="baseline_rag_generation",
                                     tracker=tracker)
    answer, citations = render_citations(text.strip(), evd)
    return {"answer": answer, "citations": citations, "retrieval_used": True, "qdrant_queries": 1, "retrieved": evd,
            "relevant": evd, "latency_ms": (time.perf_counter() - t0) * 1000, "usage": tracker.summary(),
            "route": ["hybrid_retrieval", "generation"]}
