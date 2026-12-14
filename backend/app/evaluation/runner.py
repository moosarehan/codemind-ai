"""Benchmark runner: executes modes over Dataset C and writes reproducible results.

Outputs (data/evaluation/runs/<run_name>/): results.jsonl, results.csv, summary.json, summary.md,
failure_analysis.md and SVG charts. Runs and per-question results are also stored in SQLite
(evaluation_runs / evaluation_results). Measured results are reported as they are - including
metrics where Self-RAG is worse than a baseline.
"""
from __future__ import annotations

import asyncio
import csv
import json
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver
from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import Conversation, EvaluationResult, EvaluationRun, Repository, RepositorySnapshot, utcnow
from app.database.session import session_scope
from app.evaluation import baselines, judge, metrics
from app.integrations.model_provider import UsageTracker
from app.retrieval.hybrid import RetrievalScope
from app.self_rag.graph import compile_graph
from app.self_rag.runner import run_turn

log = get_logger(__name__)
MODES = {"llm_only", "traditional_rag", "self_rag", "self_rag_no_deps", "self_rag_no_git"}
ABLATION_OPTIONS = {"self_rag": {}, "self_rag_no_deps": {"disable_dependency_tools": True},
                    "self_rag_no_git": {"disable_git_tools": True}}


def load_benchmark(path: Path, split: str | None, categories: list[str] | None, per_category: int | None,
                   question_ids: list[str] | None) -> list[dict]:
    qs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if split and split != "all":
        qs = [q for q in qs if q["split"] == split]
    if categories:
        qs = [q for q in qs if q["category"] in categories]
    if question_ids:
        qs = [q for q in qs if q["question_id"] in question_ids]
    if per_category:
        seen: dict[str, int] = defaultdict(int)
        out = []
        for q in qs:
            if seen[q["category"]] < per_category:
                out.append(q)
                seen[q["category"]] += 1
        qs = out
    return qs


class EvalContext:
    def __init__(self, repository_id: str):
        with session_scope() as db:
            repo = db.get(Repository, repository_id)
            if repo is None or not repo.active_snapshot_id:
                raise SystemExit("Repository not found or not indexed")
            snap = db.get(RepositorySnapshot, repo.active_snapshot_id)
            self.repo_id, self.repo_name, self.workspace_id, self.user_id = repo.id, repo.name, repo.workspace_id, repo.created_by
            self.snapshot_id, self.collection, self.commit_sha = snap.id, snap.collection_name, snap.commit_sha
        self.scope = RetrievalScope(self.workspace_id, self.repo_id, self.snapshot_id, self.collection)
        self.graph = compile_graph(MemorySaver())  # evaluation runs never touch user checkpoints
        self._threads: list[str] = []

    def new_thread(self) -> str:
        with session_scope() as db:
            c = Conversation(user_id=self.user_id, workspace_id=self.workspace_id, repository_id=self.repo_id,
                             snapshot_id=self.snapshot_id, title="[evaluation]", thread_id=f"eval-{uuid.uuid4()}")
            db.add(c)
            db.flush()
            self._threads.append(c.thread_id)
            return c.thread_id

    def cleanup(self) -> None:
        with session_scope() as db:
            for t in self._threads:
                c = db.scalar(select(Conversation).where(Conversation.thread_id == t))
                if c:
                    db.delete(c)


async def answer(ctx: EvalContext, mode: str, q: dict) -> dict:
    if mode == "llm_only":
        return await baselines.llm_only(q["question"], ctx.repo_name)
    if mode == "traditional_rag":
        return await baselines.traditional_rag(q["question"], ctx.repo_name, ctx.scope)
    res = await run_turn(graph=ctx.graph, user_id=ctx.user_id, thread_id=ctx.new_thread(), question=q["question"],
                         options=ABLATION_OPTIONS[mode], persist=False)
    rep = res["report"]
    return {"answer": res["answer"], "citations": res["citations"], "retrieval_used": rep["retrieval_required"],
            "qdrant_queries": rep["qdrant_queries"], "retrieved": res.get("retrieved_evidence", []),
            "relevant": res.get("relevant_evidence", []),
            "latency_ms": rep["latency_ms"], "usage": rep["model_usage"], "route": rep["route"],
            "grounding_label": rep["grounding_label"], "usefulness_score": rep["usefulness_score"], "final_status": rep["final_status"],
            "retrieval_attempts": rep["retrieval_attempts"], "generation_attempts": rep["generation_attempts"]}


async def evaluate_question(ctx: EvalContext, mode: str, q: dict, use_judge: bool, judge_grounding: bool) -> dict:
    t0 = time.perf_counter()
    rec: dict = {"question_id": q["question_id"], "mode": mode, "category": q["category"], "difficulty": q["difficulty"],
                 "answerable": q["answerable"], "expected_retrieval_required": q["expected_retrieval_required"],
                 "question": q["question"]}
    try:
        out = await answer(ctx, mode, q)
    except Exception as exc:  # recorded, never hidden
        rec.update(error=f"{type(exc).__name__}: {str(exc)[:300]}", answer="", citations=[], retrieval_used=False,
                   latency_ms=(time.perf_counter() - t0) * 1000, llm_calls=0, prompt_tokens=0, completion_tokens=0,
                   ranking=None, accepted_ranking=None, citation={"citations": 0, "correct": None}, citation_coverage=None)
        return rec
    exp = metrics.expected_keys(q)
    retrieved_keys = metrics.evidence_keys(out["retrieved"])
    accepted_keys = metrics.evidence_keys(out["relevant"])
    rec.update(
        answer=out["answer"], citations=out["citations"], retrieval_used=out["retrieval_used"],
        qdrant_queries=out["qdrant_queries"], route=out["route"], latency_ms=out["latency_ms"],
        llm_calls=out["usage"]["llm_calls"], prompt_tokens=out["usage"]["prompt_tokens"],
        completion_tokens=out["usage"]["completion_tokens"], retrieved_keys=retrieved_keys[:20], accepted_keys=accepted_keys[:20],
        ranking=metrics.ranking_metrics(retrieved_keys, exp) if (exp and out["retrieval_used"]) else None,
        accepted_ranking=metrics.ranking_metrics(accepted_keys, exp) if (exp and out["retrieval_used"]) else None,
        citation=metrics.citation_correctness(out["citations"], q), citation_coverage=metrics.citation_coverage(out["answer"]),
        grounding_label=out.get("grounding_label"), usefulness_score=out.get("usefulness_score"),
        final_status=out.get("final_status"), retrieval_attempts=out.get("retrieval_attempts"),
        generation_attempts=out.get("generation_attempts"),
    )
    if use_judge:
        jt = UsageTracker()
        try:
            rec["judge"] = await judge.judge_correctness(q, out["answer"], jt)
            if judge_grounding and q["expected_retrieval_required"]:
                rec["grounding_judge"] = await judge.judge_grounding(q, out["answer"], out["relevant"], jt)
        except Exception as exc:
            rec["judge_error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
        rec["judge_usage"] = jt.summary()
    return rec


def _svg_bars(title: str, data: dict[str, float | None], path: Path, pct: bool = True) -> None:
    items = [(k, v) for k, v in data.items() if v is not None]
    w, bar_h, pad = 560, 26, 150
    h = 50 + bar_h * len(items)
    mx = max([v for _, v in items] + [1e-9]) if not pct else 1.0
    rows = []
    for i, (k, v) in enumerate(items):
        y = 36 + i * bar_h
        bw = (w - pad - 70) * (v / mx if mx else 0)
        label = f"{v * 100:.1f}%" if pct else f"{v:,.1f}"
        rows.append(f'<text x="{pad - 8}" y="{y + 16}" text-anchor="end" font-size="12" fill="#cbd5e1">{k}</text>'
                    f'<rect x="{pad}" y="{y + 4}" width="{bw:.1f}" height="{bar_h - 8}" fill="#38bdf8" rx="3"/>'
                    f'<text x="{pad + bw + 6:.1f}" y="{y + 16}" font-size="12" fill="#e2e8f0">{label}</text>')
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" style="background:#0f172a;font-family:sans-serif">'
                    f'<text x="12" y="22" font-size="14" fill="#f8fafc">{title}</text>{"".join(rows)}</svg>', encoding="utf-8")


def _fmt(v, pct=False):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        return f"{v * 100:.1f}%" if pct else f"{v:.2f}"
    return str(v)


PCT_KEYS = {"retrieval_decision_accuracy", "retrieval_precision", "retrieval_recall", "unnecessary_retrieval_rate",
            "missed_retrieval_rate", "recall_at_10", "precision_at_10", "accepted_recall_at_10", "citation_correctness",
            "citation_coverage", "judge_answer_correctness", "judge_unanswerable_handled", "judge_grounded_claim_pct",
            "judge_unsupported_claim_rate"}


def write_outputs(out_dir: Path, results: list[dict], summaries: dict, by_cat: dict, meta: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.jsonl").write_text("\n".join(json.dumps(r, default=str) for r in results), encoding="utf-8")
    (out_dir / "results.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    cols = ["question_id", "mode", "category", "difficulty", "answerable", "expected_retrieval_required", "retrieval_used",
            "qdrant_queries", "latency_ms", "llm_calls", "prompt_tokens", "completion_tokens", "recall_at_10", "mrr",
            "citations", "citation_correctness", "citation_coverage", "grounding_label", "usefulness_score", "final_status",
            "judge_correctness", "judge_fabricates", "judge_acknowledges_missing", "grounded_pct", "unsupported_rate", "error"]
    with open(out_dir / "results.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in results:
            j = r.get("judge") or {}
            gj = r.get("grounding_judge") or {}
            rk = r.get("ranking") or {}
            w.writerow([r["question_id"], r["mode"], r["category"], r["difficulty"], r["answerable"], r["expected_retrieval_required"],
                        r.get("retrieval_used"), r.get("qdrant_queries"), round(r.get("latency_ms") or 0), r.get("llm_calls"),
                        r.get("prompt_tokens"), r.get("completion_tokens"), rk.get("recall_at_k"), rk.get("rr"),
                        r["citation"]["citations"], r["citation"]["correct"], r.get("citation_coverage"), r.get("grounding_label"),
                        r.get("usefulness_score"), r.get("final_status"), j.get("correctness"), j.get("fabricates"),
                        j.get("acknowledges_missing"), gj.get("grounded_pct"), gj.get("unsupported_rate"), r.get("error")])
    (out_dir / "summary.json").write_text(json.dumps({"meta": meta, "overall": summaries, "by_category": by_cat}, indent=2, default=str),
                                          encoding="utf-8")
    modes = list(summaries)
    keys = list(next(iter(summaries.values())).keys()) if summaries else []
    md = [f"# Evaluation results - {meta['run_name']}", "", f"- Benchmark: `{meta['benchmark']}` (split: {meta['split']}, "
          f"{meta['questions']} questions)", f"- Repository snapshot commit: `{meta['snapshot_commit']}` (benchmark pinned to "
          f"`{meta['benchmark_commit']}`)", f"- Generator: `{meta['llm_model']}`; dense embeddings: `{meta['embedding_model']}`; "
          f"sparse: `{meta['sparse_model']}`", f"- Started {meta['started']}, finished {meta['finished']}",
          "- Metrics prefixed `judge_` are **automated LLM-as-judge** judgements (same NVIDIA model, temperature 0), not human review.",
          "", "## Overall", "", "| metric | " + " | ".join(modes) + " |", "|---|" + "---|" * len(modes)]
    for k in keys:
        md.append(f"| {k} | " + " | ".join(_fmt(summaries[m][k], k in PCT_KEYS) for m in modes) + " |")
    md += ["", "## Answer correctness by category (automated judge)", "",
           "| category | " + " | ".join(modes) + " |", "|---|" + "---|" * len(modes)]
    cats = sorted({c for m in by_cat for c in by_cat[m]})
    for c in cats:
        md.append(f"| {c} | " + " | ".join(_fmt(by_cat[m].get(c, {}).get("judge_answer_correctness"), True) for m in modes) + " |")
    md += ["", "## Retrieval decision accuracy by category", "", "| category | " + " | ".join(modes) + " |", "|---|" + "---|" * len(modes)]
    for c in cats:
        md.append(f"| {c} | " + " | ".join(_fmt(by_cat[m].get(c, {}).get("retrieval_decision_accuracy"), True) for m in modes) + " |")
    md += ["", "Charts: " + ", ".join(f"`{p.name}`" for p in sorted(out_dir.glob("*.svg")))]
    (out_dir / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    for k, title in (("judge_answer_correctness", "Answer correctness (automated judge)"),
                     ("retrieval_decision_accuracy", "Retrieval decision accuracy"), ("recall_at_10", "Recall@10"),
                     ("citation_correctness", "Citation correctness"), ("judge_unsupported_claim_rate", "Unsupported claim rate (judge)")):
        _svg_bars(title, {m: summaries[m].get(k) for m in modes}, out_dir / f"chart_{k}.svg")
    _svg_bars("Average latency (ms)", {m: summaries[m].get("avg_latency_ms") for m in modes}, out_dir / "chart_latency.svg", pct=False)
    # failure analysis
    fa = ["# Failure analysis", ""]
    for m in modes:
        rs = [r for r in results if r["mode"] == m]
        fa.append(f"## {m}")
        errs = [r for r in rs if r.get("error")]
        if errs:
            fa.append(f"- Errors ({len(errs)}): " + "; ".join(f"{r['question_id']}: {r['error'][:120]}" for r in errs[:10]))
        fp = [r["question_id"] for r in rs if not r["expected_retrieval_required"] and r.get("retrieval_used")]
        fn = [r["question_id"] for r in rs if r["expected_retrieval_required"] and not r.get("retrieval_used")]
        fa.append(f"- Unnecessary retrieval: {fp or 'none'}")
        fa.append(f"- Missed necessary retrieval: {fn or 'none'}")
        low = sorted([r for r in rs if r.get("judge")], key=lambda r: r["judge"].get("correctness", 1))[:8]
        fa.append("- Lowest judged correctness:")
        for r in low:
            fa.append(f"  - {r['question_id']} ({r['category']}): {r['judge'].get('correctness')} - {r['judge'].get('rationale', '')[:200]}")
        fab = [r["question_id"] for r in rs if (r.get("judge") or {}).get("fabricates")]
        fa.append(f"- Judge flagged fabrication: {fab or 'none'}")
        fa.append("")
    (out_dir / "failure_analysis.md").write_text("\n".join(fa) + "\n", encoding="utf-8")


async def run(repository_id: str, modes: list[str], benchmark: Path, split: str, categories: list[str] | None,
              per_category: int | None, question_ids: list[str] | None, use_judge: bool, judge_grounding: bool,
              run_name: str | None, price_in: float, price_out: float) -> Path:
    s = get_settings()
    bad = set(modes) - MODES
    if bad:
        raise SystemExit(f"Unknown modes: {bad}")
    qs = load_benchmark(benchmark, split, categories, per_category, question_ids)
    ctx = EvalContext(repository_id)
    bench_commit = qs[0]["repository_commit_sha"] if qs else None
    if bench_commit and ctx.commit_sha and bench_commit != ctx.commit_sha:
        log.warning("Snapshot commit %s differs from benchmark commit %s", ctx.commit_sha, bench_commit)
    run_name = run_name or datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = s.project_root / "data" / "evaluation" / "runs" / run_name
    started = datetime.now(timezone.utc).isoformat()
    with session_scope() as db:
        er = EvaluationRun(name=run_name, mode=",".join(modes), dataset=str(benchmark.name), split=split,
                           config={"modes": modes, "questions": len(qs), "judge": use_judge, "judge_grounding": judge_grounding,
                                   "llm_model": s.llm_model, "embedding_model": s.dense_embedding_model,
                                   "max_retrieval_retries": s.max_retrieval_retries, "max_generation_retries": s.max_generation_retries,
                                   "final_top_k": s.final_top_k})
        db.add(er)
        db.flush()
        run_id = er.id
    results: list[dict] = []
    partial = out_dir / "results.partial.jsonl"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        for qi, q in enumerate(qs, start=1):
            for m in modes:
                rec = await evaluate_question(ctx, m, q, use_judge, judge_grounding)
                results.append(rec)
                with open(partial, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, default=str) + "\n")
                with session_scope() as db:
                    db.add(EvaluationResult(run_id=run_id, question_id=f"{q['question_id']}:{m}", result=json.loads(json.dumps(rec, default=str))))
                log.info("[%d/%d] %s %s -> %s (%.0f ms)", qi, len(qs), q["question_id"], m,
                         "error" if rec.get("error") else (rec.get("judge") or {}).get("correctness"), rec.get("latency_ms") or 0)
    finally:
        ctx.cleanup()
    summaries = {m: metrics.summarize([r for r in results if r["mode"] == m], price_in, price_out) for m in modes}
    by_cat = {m: {c: metrics.summarize([r for r in results if r["mode"] == m and r["category"] == c], price_in, price_out)
                  for c in sorted({r["category"] for r in results})} for m in modes}
    meta = {"run_name": run_name, "benchmark": benchmark.name, "split": split, "questions": len(qs), "modes": modes,
            "snapshot_commit": ctx.commit_sha, "benchmark_commit": bench_commit, "llm_model": s.llm_model,
            "embedding_model": s.dense_embedding_model, "sparse_model": s.sparse_embedding_model, "started": started,
            "finished": datetime.now(timezone.utc).isoformat(), "price_per_million_input": price_in,
            "price_per_million_output": price_out}
    write_outputs(out_dir, results, summaries, by_cat, meta)
    with session_scope() as db:
        er = db.get(EvaluationRun, run_id)
        er.status, er.summary, er.results_path, er.finished_at = "COMPLETED", summaries, str(out_dir), utcnow()
    partial.unlink(missing_ok=True)
    return out_dir
