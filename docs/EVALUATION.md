# Evaluation

## Datasets

| Dataset | Location | Contents |
|---|---|---|
| A - repository knowledge base | built per import | code, docs (MD/PDF/DOCX), configuration, tests, Git commits + diffs, issues/PRs of each imported repository |
| B - development repository | `datasets/demo_repository/taskvault` + `scripts/build_demo_repo.py` | original FastAPI + React + SQLite app, 18-commit history, issues, intentional doc/code discrepancies ([notes](../datasets/demo_repository/DEMO_NOTES.md)) |
| C - Self-RAG benchmark | `datasets/evaluation/benchmark.jsonl` (`scripts/build_benchmark.py`) | 150 manually authored questions: 25 general, 30 codebase, 20 architecture, 15 Git history, 15 dependency/impact, 15 tests, 15 multi-source, 15 unanswerable/adversarial; 100 held-out / 50 tuning |

Each benchmark record has: question id, repository fixture, repository commit SHA (`89ba07e8...`), question,
expected retrieval decision, expected source types, expected files, expected line ranges (computed from the code with
the project's analyzer), expected commits, reference rubric, answerable flag, difficulty, category and split.
Rubrics are only read by the evaluation judge, never by the system under test.

Public repositories for additional manual testing (licences checked on GitHub, pin with `history_depth` and the commit
recorded on the snapshot): `pallets/flask` (BSD-3-Clause), `encode/httpx` (BSD-3-Clause), `fastapi/fastapi`
(formerly `tiangolo/fastapi`, MIT). They are imported into separate repositories, never mixed into one index.

## Modes (same NVIDIA generator, embedding model, snapshot, questions and top-k budget)

- **Baseline A - normal LLM** (`llm_only`): one generation call, no retrieval.
- **Baseline B - traditional RAG** (`traditional_rag`): always one hybrid (dense + BM25, RRF) retrieval with
  `FINAL_TOP_K=10`, the same grounded-generation prompt as Self-RAG, no reflection or retries.
- **System C - Self-RAG** (`self_rag`): the full LangGraph workflow.
- Ablations: `self_rag_no_deps` (dependency-graph tools disabled), `self_rag_no_git` (Git tools disabled) to avoid
  attributing gains from structured tools to the reflection loop.

## Metrics

Deterministic: retrieval decision accuracy / precision / recall, unnecessary and missed retrieval rates, Recall@10,
Precision@10, MRR (over ranked evidence files/commits vs expected), accepted-evidence Recall@10, citation correctness
(cited file+lines overlap an expected range, or cited commit expected), citation coverage (share of substantive
sentences with a citation), latency (mean, P95), LLM calls/question, tokens, estimated cost (prices are CLI arguments;
default 0 because the hosted trial endpoint pricing is not published per token).

Automated LLM-as-judge (NVIDIA model, temperature 0; **not human review**): answer correctness vs rubric,
fabrication flag, unanswerable handling, grounded-claim percentage and unsupported-claim rate (the same ISSUP-style
claim check applied to every mode against that mode's own evidence; Baseline A has no evidence, so its
repository-specific claims count as unsupported by construction).

## Running

```powershell
backend\.venv\Scripts\python.exe scripts\run_evaluation.py --repository-id <ID> --split heldout --per-category 4 --judge --judge-grounding
backend\.venv\Scripts\python.exe scripts\run_evaluation.py --repository-id <ID> --split heldout --modes llm_only,traditional_rag,self_rag,self_rag_no_deps,self_rag_no_git --judge --judge-grounding
```

Outputs per run in `data/evaluation/runs/<name>/`: `results.csv`, `results.json(l)`, `summary.json`, `summary.md`,
`failure_analysis.md`, `chart_*.svg`; also `evaluation_runs` / `evaluation_results` rows in SQLite.

## Measured results

See the section appended below by the evaluation run(s) actually executed in this environment.

### Run `heldout-stratified-32` (executed 2026-12-14, 01:17-02:43 local)

Scope: **32 held-out questions** (4 per category, the first four held-out questions of each category), 3 modes,
automated correctness + claim-grounding judges. The full 100-question held-out set and the ablation modes were
**not** run in this session (runtime: ~85 s per Self-RAG question on the hosted endpoint plus judge calls); run them
with the commands above. Raw data: `data/evaluation/runs/heldout-stratified-32/` (`summary.md`, `results.csv`,
`failure_analysis.md`, SVG charts).

| metric | Baseline A llm_only | Baseline B traditional_rag | System C self_rag |
|---|---|---|---|
| retrieval decision accuracy | 12.5% | 87.5% | **100%** |
| unnecessary retrieval rate | 0% | 100% | **0%** |
| missed necessary retrieval rate | 100% | 0% | **0%** |
| Recall@10 (files/commits) | n/a | 86.1% | **98.6%** |
| Precision@10 | n/a | 23.9% | 24.6% |
| MRR | n/a | 0.76 | **0.80** |
| citation correctness (strict, vs expected files/ranges) | n/a | **45.4%** | 42.4% |
| citation coverage (sentences with citations) | 0% | 67.3% | **71.1%** |
| judge: answer correctness (answerable) | 14.3% | 84.8% | **93.3%** |
| judge: unanswerable handled | 50% | 100% | 100% |
| judge: grounded claims | 0% | **95.6%** | 92.3% |
| judge: unsupported claim rate | 100% | **4.1%** | 6.2% |
| mean / P95 latency | **4.5 s / 9.1 s** | 6.4 s / 10.9 s | 84.3 s / 226.6 s |
| LLM calls / question | 1 | 1 | 13.7 |
| tokens / question | 471 | 2,940 | 29,265 |

Judged correctness by category (A / B / C): codebase 0 / 100 / 100 %, architecture 0 / 84.5 / 89.5 %,
dependency 0 / 72.5 / **95** %, Git history 0 / 75 / **100** %, tests 0 / 91.8 / 93.8 %, multi-source 0 / 70 / 75 %,
general 100 / 100 / 100 %.

Interpretation (honest):
- Self-RAG's gains come from adaptive retrieval (no wasted retrieval on general questions), query rewriting and the
  structured dependency/Git tools; the largest gains are on dependency and Git-history questions. Without the
  ablation runs, the share attributable to reflection vs. structured tools is **not established**.
- Self-RAG is **worse** on latency (~13x mean) and token cost (~10x), and slightly worse than traditional RAG on
  strict citation correctness and judged grounded-claim rate. It cites more sources per answer (8.1 vs 5.3), and the
  strict metric counts supporting citations outside the benchmark's expected files as incorrect.
- Small sample (4 questions/category): differences of a few points are within noise.
- Judge caveats: several "fabrication" flags are rubric omissions rather than errors (e.g. `GET /api/auth/me` exists
  in the code but is not in the rubric for Q061). One Self-RAG failure (Q125, "What happens if I remove token
  expiration?") ended in a conservative "cannot be established" answer, scored 0.
