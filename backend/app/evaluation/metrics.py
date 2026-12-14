"""Deterministic evaluation metrics (retrieval decision, ranking, citations, latency, cost).

LLM-as-judge scores (answer correctness, claim grounding, unanswerable handling) are computed in
judge.py and always reported as automated judgements.
"""
from __future__ import annotations

import math
import re
import statistics
from typing import Any

CITE = re.compile(r"\[\d+\]")


def evidence_keys(items: list[dict]) -> list[str]:
    """Ranked, de-duplicated evidence identity keys: file paths and commit:<sha>."""
    out: list[str] = []
    for e in items:
        keys = []
        if e.get("source_type") == "GIT_HISTORY" and e.get("commit_sha"):
            keys.append(f"commit:{e['commit_sha']}")
            if e.get("file_path"):
                keys.append(e["file_path"])
        elif e.get("file_path"):
            keys.append(e["file_path"])
        elif e.get("source_type") in ("ISSUE", "PULL_REQUEST"):
            keys.append(".codemind/issues.json")
        for k in keys:
            if k not in out:
                out.append(k)
    return out


def expected_keys(q: dict) -> set[str]:
    return set(q.get("expected_files") or []) | {f"commit:{c}" for c in q.get("expected_commits") or []}


def ranking_metrics(ranked: list[str], expected: set[str], k: int = 10) -> dict:
    if not expected:
        return {}
    top = ranked[:k]
    hits = [x for x in top if x in expected]
    rr = next((1 / (i + 1) for i, x in enumerate(ranked) if x in expected), 0.0)
    return {"recall_at_k": len(set(hits)) / len(expected), "precision_at_k": (len(set(hits)) / len(top)) if top else 0.0, "rr": rr}


def _overlaps(c: dict, r: dict) -> bool:
    if c.get("file_path") != r["path"]:
        return False
    if not c.get("start_line") or not r.get("start_line"):
        return True
    return c["start_line"] <= r["end_line"] and (c.get("end_line") or c["start_line"]) >= r["start_line"]


def citation_correctness(citations: list[dict], q: dict) -> dict:
    """A citation is correct if it points to an expected commit, or to an expected file and (when the
    benchmark gives line ranges for that file) overlaps an expected range."""
    exp_files = set(q.get("expected_files") or [])
    exp_commits = set(q.get("expected_commits") or [])
    ranges = q.get("expected_line_ranges") or []
    if not citations or not (exp_files or exp_commits):
        return {"citations": len(citations), "correct": None}
    ok = 0
    for c in citations:
        if c.get("commit_sha") and c.get("source_type") == "GIT_HISTORY" and c["commit_sha"] in exp_commits:
            ok += 1
            continue
        fp = c.get("file_path")
        if c.get("source_type") in ("ISSUE", "PULL_REQUEST"):
            fp = ".codemind/issues.json"
        if fp in exp_files:
            file_ranges = [r for r in ranges if r["path"] == fp]
            if not file_ranges or any(_overlaps({**c, "file_path": fp}, r) for r in file_ranges):
                ok += 1
    return {"citations": len(citations), "correct": ok / len(citations)}


def citation_coverage(answer: str) -> float | None:
    """Share of substantive sentences carrying at least one citation marker (uniform heuristic for all modes)."""
    body = answer.split("**Limitations**")[0]
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", body) if len(s.strip()) > 40 and not s.strip().startswith(("#", "```", "|"))]
    if not sents:
        return None
    return sum(1 for s in sents if CITE.search(s)) / len(sents)


def p95(xs: list[float]) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, math.ceil(0.95 * len(xs)) - 1)]


def mean(xs: list[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return statistics.fmean(xs) if xs else None


def summarize(results: list[dict], price_in: float, price_out: float) -> dict[str, Any]:
    """Aggregate per-question results of ONE mode."""
    tp = sum(1 for r in results if r["expected_retrieval_required"] and r["retrieval_used"])
    fp = sum(1 for r in results if not r["expected_retrieval_required"] and r["retrieval_used"])
    fn = sum(1 for r in results if r["expected_retrieval_required"] and not r["retrieval_used"])
    tn = sum(1 for r in results if not r["expected_retrieval_required"] and not r["retrieval_used"])
    n = len(results) or 1
    rank = [r["ranking"] for r in results if r.get("ranking")]
    lat = [r["latency_ms"] for r in results if r.get("latency_ms") is not None]
    pt = sum(r["prompt_tokens"] for r in results)
    ct = sum(r["completion_tokens"] for r in results)
    answerable = [r for r in results if r["answerable"]]
    unanswerable = [r for r in results if not r["answerable"]]
    out = {
        "questions": len(results), "errors": sum(1 for r in results if r.get("error")),
        "retrieval_decision_accuracy": (tp + tn) / n,
        "retrieval_precision": tp / (tp + fp) if tp + fp else None, "retrieval_recall": tp / (tp + fn) if tp + fn else None,
        "unnecessary_retrieval_rate": fp / (fp + tn) if fp + tn else None,
        "missed_retrieval_rate": fn / (fn + tp) if fn + tp else None,
        "recall_at_10": mean([x["recall_at_k"] for x in rank]), "precision_at_10": mean([x["precision_at_k"] for x in rank]),
        "mrr": mean([x["rr"] for x in rank]),
        "accepted_recall_at_10": mean([r["accepted_ranking"]["recall_at_k"] for r in results if r.get("accepted_ranking")]),
        "citation_correctness": mean([r["citation"]["correct"] for r in results if r["citation"]["correct"] is not None]),
        "citation_coverage": mean([r["citation_coverage"] for r in results if r["citation_coverage"] is not None and r["expected_retrieval_required"] and r["answerable"]]),
        "avg_citations": mean([r["citation"]["citations"] for r in answerable if r["expected_retrieval_required"]]),
        "avg_latency_ms": mean(lat), "p95_latency_ms": p95(lat),
        "llm_calls_per_question": mean([r["llm_calls"] for r in results]),
        "tokens_per_question": (pt + ct) / n, "prompt_tokens_total": pt, "completion_tokens_total": ct,
        "estimated_cost_usd": round(pt / 1e6 * price_in + ct / 1e6 * price_out, 4),
        # automated (LLM-as-judge) metrics
        "judge_answer_correctness": mean([r["judge"].get("correctness") for r in answerable if r.get("judge")]),
        "judge_unanswerable_handled": mean([1.0 if r["judge"].get("acknowledges_missing") and not r["judge"].get("fabricates") else 0.0
                                            for r in unanswerable if r.get("judge")]),
        "judge_grounded_claim_pct": mean([r["grounding_judge"]["grounded_pct"] for r in results if r.get("grounding_judge") and r["grounding_judge"]["claims"]]),
        "judge_unsupported_claim_rate": mean([r["grounding_judge"]["unsupported_rate"] for r in results if r.get("grounding_judge") and r["grounding_judge"]["claims"]]),
    }
    return out
