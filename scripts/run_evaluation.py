"""Run the CodeMind benchmark (Dataset C) against an indexed repository.

Examples (from the project root):
  # quick stratified held-out run: 2 questions per category, three modes, with automated judge
  backend\\.venv\\Scripts\\python.exe scripts\\run_evaluation.py --repository-id <ID> --per-category 2 --judge
  # full held-out evaluation + ablations
  backend\\.venv\\Scripts\\python.exe scripts\\run_evaluation.py --repository-id <ID> --split heldout \\
      --modes llm_only,traditional_rag,self_rag,self_rag_no_deps,self_rag_no_git --judge --judge-grounding

The repository must be the TaskVault demo (built by scripts/build_demo_repo.py and imported via the UI,
API or scripts/e2e_api.py). Results: data/evaluation/runs/<run-name>/
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> None:
    from app.core.logging import configure_logging
    from app.evaluation.runner import run

    configure_logging()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repository-id", required=True)
    ap.add_argument("--benchmark", default=str(ROOT / "datasets" / "evaluation" / "benchmark.jsonl"))
    ap.add_argument("--modes", default="llm_only,traditional_rag,self_rag")
    ap.add_argument("--split", default="heldout", choices=["heldout", "tuning", "all"])
    ap.add_argument("--categories", default="")
    ap.add_argument("--per-category", type=int, default=None)
    ap.add_argument("--question-ids", default="")
    ap.add_argument("--judge", action="store_true", help="automated LLM-as-judge answer correctness")
    ap.add_argument("--judge-grounding", action="store_true", help="automated claim-level grounding for every mode")
    ap.add_argument("--run-name", default=None)
    ap.add_argument("--price-input-per-million", type=float, default=0.0, help="USD per 1M prompt tokens for cost estimates")
    ap.add_argument("--price-output-per-million", type=float, default=0.0)
    a = ap.parse_args()
    out = asyncio.run(run(a.repository_id, [m.strip() for m in a.modes.split(",") if m.strip()], Path(a.benchmark), a.split,
                          [c for c in a.categories.split(",") if c] or None, a.per_category,
                          [q for q in a.question_ids.split(",") if q] or None, a.judge, a.judge_grounding, a.run_name,
                          a.price_input_per_million, a.price_output_per_million))
    print(f"Results written to {out}")
    print((out / "summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
