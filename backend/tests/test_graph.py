"""Deterministic Self-RAG graph tests with a scripted fake LLM and fake retrieval tools.

Covers: general question without retrieval (0 Qdrant calls), retrieval route with grounding and
usefulness, irrelevant evidence rejection + query rewriting, unsupported answer -> regeneration,
retry-limit termination with an insufficient-evidence response, safeguard override, rejected
requests, and that per-turn state resets while messages persist across turns (checkpointing)."""
from __future__ import annotations

import asyncio
import json

import pytest
from langgraph.checkpoint.memory import MemorySaver

from app.retrieval.evidence import Evidence
from app.self_rag import graph as G
from app.self_rag.nodes import planner as planner_mod
from app.self_rag.nodes import retrieve as retrieve_mod
from app.self_rag.nodes import retrieval_decision as rd_mod
from app.self_rag.nodes.base import Services
from app.self_rag.state import initial_turn_state

from .conftest import make_user_repo


class FakeLLM:
    """Routes each call by node name to a scripted response (list = successive calls)."""

    def __init__(self, script: dict):
        self.script = {k: (v if isinstance(v, list) else [v]) for k, v in script.items()}
        self.calls: list[str] = []

    def _next(self, node):
        self.calls.append(node)
        seq = self.script.get(node)
        if not seq:
            raise AssertionError(f"unexpected LLM call for node {node}")
        return seq.pop(0) if len(seq) > 1 else seq[0]

    async def structured(self, messages, schema, *, node, tracker=None, **kw):
        if schema.__name__ == "CombinedGrounding":
            # Single-call ISSUP: merge the scripted claim-extraction and verification steps into one response.
            claims = self._next("claim_extraction")
            claims = claims(messages) if callable(claims) else claims
            g = self._next(node)
            g = g(messages) if callable(g) else g
            by_id = {v["claim_id"]: v for v in g.get("verdicts", [])}
            merged = [{**c, **{k: v for k, v in by_id.get(c["claim_id"], {"status": "UNSUPPORTED"}).items() if k != "claim_id"}}
                      for c in claims.get("claims", [])]
            return schema.model_validate({"claims": merged, "overall": g["overall"],
                                          "needs_more_evidence": g.get("needs_more_evidence", False), "feedback": g.get("feedback", "")})
        out = self._next(node)
        return schema.model_validate(out(messages) if callable(out) else out)

    async def chat(self, messages, *, node="x", tracker=None, **kw):
        out = self._next(node)
        return out(messages) if callable(out) else out


CODE = Evidence(source_type="SOURCE_CODE", retrieval_method="hybrid", chunk_id="c1", file_path="app/security.py",
                start_line=62, end_line=82, symbol="validate_token", content="def validate_token(token):\n    if exp <= now: raise TokenError('token expired')")
NOISE = Evidence(source_type="DOCUMENTATION", retrieval_method="hybrid", chunk_id="c2", file_path="README.md",
                 start_line=1, end_line=5, content="# Project\nA file vault.")


@pytest.fixture()
def setup(db, monkeypatch):
    u, ws, repo, snap, conv = make_user_repo(db, f"g{id(monkeypatch)}@example.com")
    calls = {"hybrid": 0, "queries": []}
    results = {"seq": [[CODE, NOISE]]}

    async def fake_search(query, scope, **kw):
        calls["hybrid"] += 1
        calls["queries"].append(query)
        if "by_query" in results:
            items = results["by_query"](query)
        else:
            seq = results["seq"]
            items = seq.pop(0) if len(seq) > 1 else seq[0]
        return [Evidence(**{**e.model_dump(), "snapshot_id": scope.snapshot_id}) for e in items]

    monkeypatch.setattr(retrieve_mod, "search", fake_search)
    monkeypatch.setattr(retrieve_mod, "symbol_evidence", lambda scope, s: [])
    monkeypatch.setattr(planner_mod, "find_symbols", lambda sid, name, limit=10: [])
    monkeypatch.setattr(rd_mod, "_symbol_checker", lambda sid: (lambda name: False))
    ids = dict(user_id=u.id, workspace_id=ws.id, repository_id=repo.id, repository_name="demo", snapshot_id=snap.id,
               collection=snap.collection_name, thread_id=conv.thread_id)
    return ids, calls, results


def run_graph(ids, llm, question, checkpointer=None, thread=None):
    g = G.compile_graph(checkpointer or MemorySaver())
    inp = initial_turn_state(question, max_retrieval=2, max_generation=2, max_seconds=120, **ids)
    cfg = {"configurable": {"thread_id": thread or ids["thread_id"], "services": Services(llm=llm)}, "recursion_limit": 60}
    return asyncio.run(g.ainvoke(inp, cfg)), g, cfg


DECIDE_NO = {"retrieval_required": False, "decision": "NO_RETRIEVAL", "intent": "GENERAL_PROGRAMMING", "required_sources": [],
             "search_queries": [], "confidence": 0.97, "decision_reason": "General concept."}
DECIDE_CODE = {"retrieval_required": True, "decision": "RETRIEVE_CODE", "intent": "CODEBASE_ANALYSIS",
               "required_sources": ["SOURCE_CODE"], "search_queries": ["token expiry check"], "confidence": 0.95,
               "decision_reason": "Repository specific."}
PLAN = {"hybrid_queries": [{"query": "token expiry check", "source_types": ["SOURCE_CODE"]}], "symbols": [], "rationale": "r"}
GRADES_GOOD = {"grades": [{"evidence_id": "E1", "label": "RELEVANT", "score": 0.95, "explanation": "checks exp"},
                          {"evidence_id": "E2", "label": "IRRELEVANT", "score": 0.05, "explanation": "readme"}]}
SUFFICIENT = {"status": "SUFFICIENT", "sufficient": True, "reason": "ok"}
CLAIMS = {"claims": [{"claim_id": "C1", "text": "validate_token raises on expiry", "cited_evidence": ["E1"], "repository_specific": True}]}
SUPPORTED = {"verdicts": [{"claim_id": "C1", "status": "SUPPORTED", "supporting_evidence": ["E1"]}], "overall": "FULLY_SUPPORTED"}
USEFUL = {"score": 5, "covers_question": True}


def test_general_question_skips_retrieval(setup):
    ids, calls, _ = setup
    llm = FakeLLM({"retrieval_decision": DECIDE_NO, "direct_generation": "DI is a pattern [E3].",
                   "scope_and_usefulness_check": USEFUL})
    out, _, _ = run_graph(ids, llm, "What is dependency injection?")
    assert out["route"] == ["validate_input", "contextualize_question", "retrieval_decision", "direct_generation",
                            "scope_and_usefulness_check", "finalize"]
    assert calls["hybrid"] == 0 and out["retrieval_stats"]["qdrant_queries"] == 0
    assert out["citations"] == [] and "[E3]" not in out["final_answer"]


def test_repository_question_full_reflection(setup):
    ids, calls, _ = setup
    llm = FakeLLM({"retrieval_decision": DECIDE_CODE, "retrieval_planner": PLAN, "relevance_grader": GRADES_GOOD,
                   "evidence_sufficiency": SUFFICIENT, "generation": "Expiry is checked in `validate_token` [E1].",
                   "claim_extraction": CLAIMS, "grounding_grader": SUPPORTED, "usefulness_grader": USEFUL})
    out, _, _ = run_graph(ids, llm, "Where is token expiration checked?")
    assert out["route"][-5:] == ["evidence_sufficiency", "generation", "grounding_grader", "usefulness_grader", "finalize"]
    assert [d["evidence_id"] for d in out["relevant_documents"]] == ["E1"]
    assert [d["evidence_id"] for d in out["rejected_documents"]] == ["E2"]
    assert out["final_answer"].startswith("Expiry is checked in `validate_token` [1].")
    c = out["citations"][0]
    assert (c["file_path"], c["start_line"], c["end_line"]) == ("app/security.py", 62, 82)


def test_irrelevant_evidence_triggers_query_rewrite_then_succeeds(setup):
    ids, calls, results = setup
    results["by_query"] = lambda q: [CODE] if "validate_token" in q else [NOISE]
    llm = FakeLLM({
        "retrieval_decision": DECIDE_CODE, "retrieval_planner": PLAN,
        "relevance_grader": [{"grades": [{"evidence_id": "E1", "label": "IRRELEVANT", "score": 0.1, "explanation": "x"}]},
                             {"grades": [{"evidence_id": "E2", "label": "RELEVANT", "score": 0.9, "explanation": "y"}]}],
        "evidence_sufficiency": SUFFICIENT,
        "query_rewriter": {"hybrid_queries": [{"query": "validate_token exp claim comparison"}], "rationale": "use identifier"},
        "generation": "Checked in validate_token [E2].",
        "claim_extraction": {"claims": [{"claim_id": "C1", "text": "x", "cited_evidence": ["E2"], "repository_specific": True}]},
        "grounding_grader": SUPPORTED, "usefulness_grader": USEFUL})
    out, _, _ = run_graph(ids, llm, "Where is token expiration checked?")
    assert "query_rewriter" in out["route"] and out["retrieval_attempts"] == 1
    assert calls["queries"][-1] == "validate_token exp claim comparison"
    assert out["final_status"] == "answered" and out["citations"][0]["file_path"] == "app/security.py"


def test_unsupported_claim_regenerated(setup):
    ids, _, _ = setup
    llm = FakeLLM({
        "retrieval_decision": DECIDE_CODE, "retrieval_planner": PLAN, "relevance_grader": GRADES_GOOD,
        "evidence_sufficiency": SUFFICIENT,
        "generation": "validate_token checks expiry [E1] and also rotates keys hourly [E1].",
        "claim_extraction": [
            {"claims": [{"claim_id": "C1", "text": "checks expiry", "cited_evidence": ["E1"]},
                        {"claim_id": "C2", "text": "rotates keys hourly", "cited_evidence": ["E1"]}]},
            CLAIMS],
        "grounding_grader": [
            {"verdicts": [{"claim_id": "C1", "status": "SUPPORTED"}, {"claim_id": "C2", "status": "UNSUPPORTED",
                                                                      "explanation": "not in evidence"}],
             "overall": "PARTIALLY_SUPPORTED", "needs_more_evidence": False, "feedback": "remove C2"},
            SUPPORTED],
        "regenerate": lambda msgs: "validate_token checks expiry [E1]." if "rotates keys hourly" in msgs[1]["content"] else "BAD",
        "usefulness_grader": USEFUL})
    out, _, _ = run_graph(ids, llm, "How are tokens validated?")
    assert out["route"].count("grounding_grader") == 2 and "regenerate" in out["route"]
    assert "rotates keys" not in out["final_answer"] and out["grounding_result"]["overall"] == "FULLY_SUPPORTED"


def test_retry_limits_end_in_insufficient_evidence(setup):
    ids, calls, results = setup
    results["seq"] = [[NOISE]]
    llm = FakeLLM({"retrieval_decision": DECIDE_CODE, "retrieval_planner": PLAN,
                   "relevance_grader": lambda m: {"grades": [{"evidence_id": eid, "label": "IRRELEVANT", "score": 0.0, "explanation": "no"}
                                                             for eid in __import__("re").findall(r'id="(E\d+)"', m[1]["content"])]},
                   "query_rewriter": {"hybrid_queries": [{"query": "refresh token rotation"}]}})
    out, _, _ = run_graph(ids, llm, "How does refresh token rotation work in this repository?")
    assert out["final_status"] == "insufficient_evidence"
    assert out["retrieval_attempts"] == 2  # max_retrieval=2
    assert "could not find evidence" in out["final_answer"] and out["citations"] == []
    assert "generation" not in out["route"]  # never hallucinated an answer


def test_safeguard_forces_retrieval_for_repository_phrasing(setup):
    ids, calls, _ = setup
    llm = FakeLLM({"retrieval_decision": {**DECIDE_NO, "confidence": 0.99}, "retrieval_planner": PLAN,
                   "relevance_grader": GRADES_GOOD, "evidence_sufficiency": SUFFICIENT, "generation": "In validate_token [E1].",
                   "claim_extraction": CLAIMS, "grounding_grader": SUPPORTED, "usefulness_grader": USEFUL})
    out, _, _ = run_graph(ids, llm, "Where is token expiry checked in this repository?")
    assert out["retrieval_required"] and out["retrieval_decision"]["safeguard_overrides"]
    assert calls["hybrid"] >= 1


def test_low_confidence_forces_retrieval(setup):
    ids, calls, _ = setup
    llm = FakeLLM({"retrieval_decision": {**DECIDE_NO, "confidence": 0.3}, "retrieval_planner": PLAN,
                   "relevance_grader": GRADES_GOOD, "evidence_sufficiency": SUFFICIENT, "generation": "x [E1]",
                   "claim_extraction": CLAIMS, "grounding_grader": SUPPORTED, "usefulness_grader": USEFUL})
    out, _, _ = run_graph(ids, llm, "Explain hashing approach")
    assert out["retrieval_required"] and "confidence" in out["retrieval_decision"]["safeguard_overrides"][0]


def test_invalid_request_rejected(setup):
    ids, _, _ = setup
    llm = FakeLLM({})
    out, _, _ = run_graph({**ids, "user_id": "someone-else"}, llm, "hi")
    assert out["final_status"] == "rejected" and out["route"] == ["validate_input", "finalize"] and llm.calls == []


def test_state_resets_per_turn_and_messages_persist(setup):
    ids, calls, _ = setup
    saver = MemorySaver()
    llm = FakeLLM({"retrieval_decision": DECIDE_CODE, "retrieval_planner": PLAN, "relevance_grader": GRADES_GOOD,
                   "evidence_sufficiency": SUFFICIENT, "generation": "In validate_token [E1].", "claim_extraction": CLAIMS,
                   "grounding_grader": SUPPORTED, "usefulness_grader": USEFUL,
                   "contextualize_question": {"standalone_question": "Which tests cover validate_token?", "is_follow_up": True}})
    out1, g, cfg = run_graph(ids, llm, "Where is token expiry checked?", checkpointer=saver)
    inp = initial_turn_state("Which tests cover it?", max_retrieval=2, max_generation=2, max_seconds=120, **ids)
    out2 = asyncio.run(g.ainvoke(inp, cfg))
    assert len(out2["messages"]) == 4  # human, ai, human, ai
    assert out2["standalone_question"] == "Which tests cover validate_token?"
    assert out2["retrieval_attempts"] == 0 and out2["route"][0] == "validate_input"
    assert set(out2["evidence_registry"]) == {"E1", "E2"}  # fresh numbering, not accumulated across turns
    snap = g.get_state(cfg)
    assert len(snap.values["messages"]) == 4


@pytest.mark.parametrize("single_call", [True, False])
def test_grounding_modes_both_regenerate_unsupported_answer(setup, single_call):
    """ISSUP behaves the same whether claims are extracted+verified in one call (default) or two calls."""
    from app.core.config import get_settings
    s = get_settings()
    old = s.grounding_single_call
    s.grounding_single_call = single_call
    try:
        test_unsupported_claim_regenerated(setup)
    finally:
        s.grounding_single_call = old


def test_single_call_grounding_falls_back_to_two_calls_on_invalid_output(setup):
    """If the combined ISSUP output cannot be parsed (e.g. truncated JSON), the two-call check is used instead of a
    blanket PARTIALLY_SUPPORTED verdict."""
    ids, _, _ = setup

    class BadCombinedLLM(FakeLLM):
        async def structured(self, messages, schema, *, node, tracker=None, **kw):
            if schema.__name__ == "CombinedGrounding":
                raise ValueError("truncated JSON")
            return await super().structured(messages, schema, node=node, tracker=tracker, **kw)

    llm = BadCombinedLLM({"retrieval_decision": DECIDE_CODE, "retrieval_planner": PLAN, "relevance_grader": GRADES_GOOD,
                          "evidence_sufficiency": SUFFICIENT, "generation": "In validate_token [E1].",
                          "claim_extraction": CLAIMS, "grounding_grader": SUPPORTED, "usefulness_grader": USEFUL})
    out, _, _ = run_graph(ids, llm, "Where is the token expiry checked?")
    assert out["grounding_result"]["overall"] == "FULLY_SUPPORTED" and out["final_status"] == "answered"
    assert "claim_extraction" in llm.calls  # the two-call path ran
