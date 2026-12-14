"""Recall@10 investigation: separate first-round retrieval quality from the extra retrieval done by retry loops.

For each question and grounding mode (single-call vs two-call ISSUP), runs the real Self-RAG graph (persist=False) N
times and records: recall@10 over the FIRST retrieval round only, recall@10 over everything retrieved (the metric used
in the evaluation), retrieval rounds, final status and the planner's first-round queries.

Usage: backend\\.venv\\Scripts\\python.exe scripts\\recall_investigation.py --repository-id ID --question-ids Q059,Q091 --repeats 2
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import get_settings  # noqa: E402
from app.evaluation import metrics  # noqa: E402
from app.evaluation.runner import EvalContext, load_benchmark  # noqa: E402
from app.self_rag.runner import run_turn  # noqa: E402


async def one(ctx: EvalContext, q: dict) -> dict:
    res = await run_turn(graph=ctx.graph, user_id=ctx.user_id, thread_id=ctx.new_thread(), question=q["question"],
                         options={}, persist=False)
    rep = res["report"]
    retrieved = res.get("retrieved_evidence", [])
    rounds = [e for e in rep["events"] if e["node"] == "retrieval_execution"]
    first_n = int((rounds[0].get("data") or {}).get("count") or 0) if rounds else 0
    exp = metrics.expected_keys(q)
    first_keys = metrics.evidence_keys(retrieved[:first_n])
    all_keys = metrics.evidence_keys(retrieved)
    planner = next((e for e in rep["events"] if e["node"] == "retrieval_planner"), {})
    return {
        "first_round_recall@10": metrics.ranking_metrics(first_keys, exp).get("recall_at_k"),
        "all_rounds_recall@10": metrics.ranking_metrics(all_keys, exp).get("recall_at_k"),
        "retrieval_rounds": len(rounds), "final_status": rep["final_status"], "grounding": rep["grounding_label"],
        "missing_first_round": sorted(exp - set(first_keys[:10])),
        "planner_summary": (planner.get("summary") or "")[:300], "latency_s": round(rep["latency_ms"] / 1000, 1),
    }


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repository-id", required=True)
    ap.add_argument("--question-ids", required=True)
    ap.add_argument("--repeats", type=int, default=2)
    a = ap.parse_args()
    qs = load_benchmark(ROOT / "datasets" / "evaluation" / "benchmark.jsonl", "all", None, None, a.question_ids.split(","))
    ctx = EvalContext(a.repository_id)
    s = get_settings()
    out = []
    try:
        for single in (True, False):
            s.grounding_single_call = single
            for q in qs:
                for rep in range(a.repeats):
                    r = await one(ctx, q)
                    r.update(question_id=q["question_id"], grounding_single_call=single, repeat=rep + 1)
                    out.append(r)
                    print(json.dumps(r), flush=True)
    finally:
        ctx.cleanup()
    path = ROOT / "data" / "evaluation" / "runs" / f"recall-investigation-{int(time.time())}.json"
    path.write_text(json.dumps(out, indent=2))
    print("written", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
