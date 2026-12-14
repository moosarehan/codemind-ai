"""LangGraph assembly of the Self-RAG workflow.

START -> validate_input -> contextualize_question -> retrieval_decision
  no retrieval: direct_generation -> scope_and_usefulness_check -> {finalize | switch_to_retrieval ->
                retrieval_planner | direct_regeneration -> scope_and_usefulness_check | insufficient_evidence}
  retrieval:    retrieval_planner -> retrieval_execution -> evidence_merger -> relevance_grader ->
                evidence_sufficiency -> {generation | query_rewriter -> retrieval_planner | insufficient_evidence}
                generation -> grounding_grader -> {usefulness_grader | query_rewriter | regenerate ->
                grounding_grader | insufficient_evidence}
                usefulness_grader -> {finalize | query_rewriter | regenerate}
finalize / insufficient_evidence -> END
"""
from __future__ import annotations

import time

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from app.self_rag import routing as R
from app.self_rag.nodes.base import event, traced
from app.self_rag.nodes.contextualize import contextualize_question
from app.self_rag.nodes.direct_generation import direct_generation, direct_regeneration
from app.self_rag.nodes.finalize import finalize, insufficient_evidence
from app.self_rag.nodes.generate import generation
from app.self_rag.nodes.grounding_grader import grounding_grader
from app.self_rag.nodes.merge_evidence import evidence_merger
from app.self_rag.nodes.planner import retrieval_planner
from app.self_rag.nodes.regenerate import regenerate
from app.self_rag.nodes.relevance_grader import relevance_grader
from app.self_rag.nodes.retrieval_decision import retrieval_decision
from app.self_rag.nodes.retrieve import retrieval_execution
from app.self_rag.nodes.rewrite import query_rewriter
from app.self_rag.nodes.sufficiency import evidence_sufficiency
from app.self_rag.nodes.usefulness_grader import scope_and_usefulness_check, usefulness_grader
from app.self_rag.nodes.validate import validate_input
from app.self_rag.state import SelfRAGState


@traced("switch_to_retrieval")
async def switch_to_retrieval(state: dict, config: RunnableConfig) -> dict:
    t0 = time.perf_counter()
    decision = dict(state.get("retrieval_decision") or {})
    decision.update(retrieval_required=True, decision="RETRIEVE_CODE", intent="CODEBASE_ANALYSIS",
                    required_sources=["SOURCE_CODE", "DOCUMENTATION"],
                    search_queries=[state["standalone_question"]])
    return {"retrieval_required": True, "retrieval_decision": decision, "retrieval_sources": decision["required_sources"],
            "retrieval_attempts": state.get("retrieval_attempts", 0) + 1, "candidate_answer": "",
            **event(state, "switch_to_retrieval",
                    "Scope check found the direct answer needs repository evidence; switching to retrieval.", started=t0)}


NODES = {
    "validate_input": validate_input, "contextualize_question": contextualize_question,
    "retrieval_decision": retrieval_decision, "direct_generation": direct_generation,
    "scope_and_usefulness_check": scope_and_usefulness_check, "direct_regeneration": direct_regeneration,
    "switch_to_retrieval": switch_to_retrieval, "retrieval_planner": retrieval_planner,
    "retrieval_execution": retrieval_execution, "evidence_merger": evidence_merger, "relevance_grader": relevance_grader,
    "evidence_sufficiency": evidence_sufficiency, "query_rewriter": query_rewriter, "generation": generation,
    "grounding_grader": grounding_grader, "regenerate": regenerate, "usefulness_grader": usefulness_grader,
    "finalize": finalize, "insufficient_evidence": insufficient_evidence,
}

# Static description of the conditional edges, used by the frontend graph visualization.
EDGES = [
    ("__start__", "validate_input", None),
    ("validate_input", "contextualize_question", "valid"), ("validate_input", "finalize", "rejected"),
    ("contextualize_question", "retrieval_decision", None),
    ("retrieval_decision", "direct_generation", "no retrieval"), ("retrieval_decision", "retrieval_planner", "retrieval required"),
    ("direct_generation", "scope_and_usefulness_check", None),
    ("scope_and_usefulness_check", "finalize", "sufficient"), ("scope_and_usefulness_check", "switch_to_retrieval", "needs evidence"),
    ("scope_and_usefulness_check", "direct_regeneration", "needs revision"),
    ("scope_and_usefulness_check", "insufficient_evidence", "retry limit"),
    ("direct_regeneration", "scope_and_usefulness_check", None), ("switch_to_retrieval", "retrieval_planner", None),
    ("retrieval_planner", "retrieval_execution", None), ("retrieval_execution", "evidence_merger", None),
    ("evidence_merger", "relevance_grader", None), ("relevance_grader", "evidence_sufficiency", None),
    ("evidence_sufficiency", "generation", "sufficient"), ("evidence_sufficiency", "query_rewriter", "insufficient"),
    ("evidence_sufficiency", "insufficient_evidence", "retry limit"), ("query_rewriter", "retrieval_planner", None),
    ("generation", "grounding_grader", None),
    ("grounding_grader", "usefulness_grader", "supported"), ("grounding_grader", "query_rewriter", "missing evidence"),
    ("grounding_grader", "regenerate", "unsupported"), ("grounding_grader", "insufficient_evidence", "retry limit"),
    ("regenerate", "grounding_grader", None),
    ("usefulness_grader", "finalize", "useful"), ("usefulness_grader", "query_rewriter", "needs evidence"),
    ("usefulness_grader", "regenerate", "needs revision"),
    ("finalize", "__end__", None), ("insufficient_evidence", "__end__", None),
]


def build_graph() -> StateGraph:
    g = StateGraph(SelfRAGState)
    for name, fn in NODES.items():
        g.add_node(name, fn)
    g.add_edge(START, "validate_input")
    g.add_conditional_edges("validate_input", R.after_validate, ["contextualize_question", "finalize"])
    g.add_edge("contextualize_question", "retrieval_decision")
    g.add_conditional_edges("retrieval_decision", R.after_decision, ["retrieval_planner", "direct_generation"])
    g.add_edge("direct_generation", "scope_and_usefulness_check")
    g.add_conditional_edges("scope_and_usefulness_check", R.after_scope_check,
                            ["finalize", "switch_to_retrieval", "direct_regeneration", "insufficient_evidence"])
    g.add_edge("direct_regeneration", "scope_and_usefulness_check")
    g.add_edge("switch_to_retrieval", "retrieval_planner")
    g.add_edge("retrieval_planner", "retrieval_execution")
    g.add_edge("retrieval_execution", "evidence_merger")
    g.add_edge("evidence_merger", "relevance_grader")
    g.add_edge("relevance_grader", "evidence_sufficiency")
    g.add_conditional_edges("evidence_sufficiency", R.after_sufficiency,
                            ["generation", "query_rewriter", "insufficient_evidence"])
    g.add_edge("query_rewriter", "retrieval_planner")
    g.add_edge("generation", "grounding_grader")
    g.add_conditional_edges("grounding_grader", R.after_grounding,
                            ["usefulness_grader", "query_rewriter", "regenerate", "insufficient_evidence"])
    g.add_edge("regenerate", "grounding_grader")
    g.add_conditional_edges("usefulness_grader", R.after_usefulness, ["finalize", "query_rewriter", "regenerate"])
    g.add_edge("finalize", END)
    g.add_edge("insufficient_evidence", END)
    return g


def compile_graph(checkpointer=None):
    return build_graph().compile(checkpointer=checkpointer)
