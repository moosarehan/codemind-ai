"""Typed LangGraph state for the Self-RAG workflow.

`messages` uses the add_messages reducer and is persisted across turns by the SQLite checkpointer.
Every other field is per-turn working state that is explicitly reset at the start of each user
question (see ``initial_turn_state``), so retrieved documents and retry counters never leak from
one question into the next.
"""
from __future__ import annotations

import time
import uuid
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, HumanMessage
from langgraph.graph.message import add_messages


class SelfRAGState(TypedDict, total=False):
    # persistent conversation memory
    messages: Annotated[list[AnyMessage], add_messages]
    conversation_summary: str
    # identity / scope
    run_id: str
    user_id: str
    workspace_id: str
    repository_id: str
    repository_name: str
    snapshot_id: str
    collection: str
    thread_id: str
    # question
    original_question: str
    standalone_question: str
    # RETRIEVE
    retrieval_required: bool
    retrieval_decision: dict
    retrieval_intent: str
    retrieval_sources: list[str]
    search_queries: list[str]
    retrieval_plan: dict
    # retrieval results
    retrieved_documents: list[dict]
    relevant_documents: list[dict]
    rejected_documents: list[dict]
    dependency_results: list[dict]
    git_results: list[dict]
    issue_results: list[dict]
    evidence_registry: dict[str, dict]
    relevance_grades: list[dict]
    sufficiency: dict
    query_history: list[str]
    retrieval_stats: dict
    # generation & reflection
    candidate_answer: str
    answer_claims: list[dict]
    grounding_result: dict
    usefulness_score: int | None
    usefulness_result: dict
    reflection_feedback: str
    citations: list[dict]
    # control
    retrieval_attempts: int
    generation_attempts: int
    maximum_retries: dict
    deadline: float
    route: list[str]
    token_usage: dict
    timing_information: dict
    reflection_events: list[dict]
    errors: list[str]
    limitations: list[str]
    final_answer: str
    final_status: str
    options: dict


def initial_turn_state(question: str, *, user_id: str, workspace_id: str, repository_id: str, repository_name: str,
                       snapshot_id: str, collection: str, thread_id: str, max_retrieval: int, max_generation: int,
                       max_seconds: int, options: dict | None = None) -> dict[str, Any]:
    """Input for one graph invocation: appends the question and resets all per-turn state."""
    return {
        "messages": [HumanMessage(content=question)],
        "run_id": str(uuid.uuid4()),
        "user_id": user_id, "workspace_id": workspace_id, "repository_id": repository_id,
        "repository_name": repository_name, "snapshot_id": snapshot_id, "collection": collection, "thread_id": thread_id,
        "original_question": question, "standalone_question": question,
        "retrieval_required": False, "retrieval_decision": {}, "retrieval_intent": "", "retrieval_sources": [],
        "search_queries": [], "retrieval_plan": {},
        "retrieved_documents": [], "relevant_documents": [], "rejected_documents": [], "dependency_results": [],
        "git_results": [], "issue_results": [], "evidence_registry": {}, "relevance_grades": [], "sufficiency": {},
        "query_history": [], "retrieval_stats": {"qdrant_queries": 0, "tool_calls": {}, "retrieved_total": 0},
        "candidate_answer": "", "answer_claims": [], "grounding_result": {}, "usefulness_score": None,
        "usefulness_result": {}, "reflection_feedback": "", "citations": [],
        "retrieval_attempts": 0, "generation_attempts": 0,
        "maximum_retries": {"retrieval": max_retrieval, "generation": max_generation},
        "deadline": time.time() + max_seconds,
        "route": [], "token_usage": {}, "timing_information": {}, "reflection_events": [], "errors": [],
        "limitations": [], "final_answer": "", "final_status": "", "options": options or {},
    }
