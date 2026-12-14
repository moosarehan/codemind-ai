# Performance: answer latency, streaming, ingestion and Lighthouse

All numbers below were measured on 2026-12-14 on the development machine (Windows 10, 8 GB RAM, HDD, Defender
active), against the live NVIDIA endpoints and native Qdrant. They are single-machine measurements, not benchmarks
of any other environment. Raw artefacts are under `data/evaluation/runs/` and `data/e2e/`.

## 1. Live answer streaming

The backend now streams answer tokens as they are generated:

- `NvidiaProvider.chat_stream` calls `/chat/completions` with `stream: true`. Only `delta.content` is forwarded;
  reasoning deltas are ignored. Transient errors are retried only before the first token, so text is never duplicated.
- The answer-producing nodes (`generation`, `regenerate`, `direct_generation`, `direct_regeneration`,
  `insufficient_evidence`) emit `draft_start` and `token` events, which `POST /api/chat/stream` relays as SSE.
- The UI shows the tokens in a box labelled **"Draft · not yet verified"**. The verified answer (the `final`
  event, sent after the ISSUP/ISUSE checks) replaces it. A regeneration starts a new draft. A draft is never shown
  as the final answer.
- Evaluation runs and unit tests have no listener, so they keep using non-streaming calls (`STREAM_ANSWER_TOKENS`
  switches streaming off entirely).

Verified by backend tests (`test_provider.py`: content-only tokens, usage, retry-before-first-token, auth error) and
the Playwright full flow, which asserts that the draft region appears with text and is then replaced by the cited
answer.

## 2. Answer latency

Changes:

1. **Single-call ISSUP** (`GROUNDING_SINGLE_CALL=true`, default): claims are extracted and verified in one
   structured call (`prompts/grounding_combined.py`) instead of two. The two-call path remains, and both are covered
   by `test_grounding_modes_both_regenerate_unsupported_answer`.
2. **Streaming** (above) reduces the time until the user sees text; it does not change total time.
3. **Early generation on PARTIAL evidence** (`PARTIAL_EVIDENCE_GENERATES`) was tried and is **off by default**
   because it lowered judged correctness (see below).

Same 32 held-out questions (stratified, 4 per category), same snapshot, Self-RAG mode, automated LLM judge:

| Run | Mean | Median | P95 | Retrieval Q mean | General Q mean | LLM calls/Q | Tokens/Q | Judged correctness | Decision acc. |
|---|---|---|---|---|---|---|---|---|---|
| Before (original) | 84.3 s | 60.7 s | 226.3 s | 95.1 s | 8.4 s | 13.7 | 29,265 | 0.942 | 1.000 |
| After v1 (early generation ON) | 41.1 s | 34.9 s | 79.0 s | 45.9 s | 7.8 s | 9.6 | 16,927 | **0.874** | 1.000 |
| **After v2 (default)** | **55.5 s** | **29.6 s** | **124.6 s** | 62.4 s | 7.5 s | 10.9 | 26,776 | **0.940** | 1.000 |

Default configuration vs before: mean **−34%**, median **−51%**, P95 **−45%**, with the same judged correctness.
Other metrics for v2 vs before: grounded claims 92.3% → 93.1%, unsupported claims 6.2% → 5.2%, citation correctness
42.4% → 43.5%, unanswerable handling 100% → 100%, **Recall@10 98.6% → 91.7% (lower)**. Retrieval code did not
change; the drop is most likely from variation in model-written rewritten queries and was not investigated further.
The judge is an automated LLM; differences of a few points on 32 questions are within noise.

**Recall@10 investigation (completed).** Only 4 of 24 retrieval questions changed (Q059, Q091, Q109, Q122).
`scripts/recall_investigation.py` re-ran them 2× each in both grounding modes and measured first-round recall
separately (15 of 16 runs completed; `data/e2e/recall-investigation.log`). Findings:
- **Run-to-run variance from the LLM retrieval planner**, not the code changes. With identical code, Q059 scored
  first-round recall 0.67 and 1.0 on two runs, and Q109 scored 1.0 and 0.5. Q091's drop did not reproduce (1.0 in all 4 runs).
- **The single-call grounding check is not the cause.** The two-call variant missed the same files (Q109
  `test_users_api.py`, Q122 `config.py`).
- **One real, pre-existing weakness:** Q122 ("does the documented token lifetime match the code?", the planted
  doc/code discrepancy) missed `backend/app/config.py` in every repeat of both variants, even after 4 rounds. The
  original run found it by chance. The planner searches the documentation but does not reliably search for the
  config constant. This is a candidate for a planner improvement and is not fixed.
- The recall metric counts files retrieved across *all* rounds, so it also rewards answers that needed more retry
  loops; fewer loops can lower recall without retrieval getting worse.

Why v1 was rejected: on Q106, Q122 and Q124 (tests and multi-source) it answered after one or two retrieval rounds
instead of four, and the judge found invented details. Q091 passed the single-call grounding check where the two-call
check had returned "insufficient evidence". Q005 and Q137 changed without any route difference (sampling variance).
Data: `data/evaluation/runs/latency-comparison.json`, `latency-after-v2/`, `latency-after-32/`, `latency-after-rest/`.

## 3. Ingestion latency

Changes:

- Embedding batches now run concurrently (`asyncio.gather`), bounded by `NVIDIA_MAX_CONCURRENT_REQUESTS`
  (2 → 4) and the RPM limiter. Batch size went from 8 to 32 texts.
- BM25 encoding and the Qdrant upsert of one part run in a worker thread while the next part is embedded, with
  parts of 256 chunks (was 32).
- Git history: per-commit `git show` calls run in a pool of 8 threads.
- **Robustness fix found during the public import:** NVIDIA's embedding endpoint can refuse input under content
  screening (HTTP 422). Previously one refused chunk failed the whole job. Now the batch is bisected to the refused
  chunk(s), only those are excluded (never replaced by fake vectors), SQLite and Qdrant stay consistent, and the job
  log reports them.

Warm re-import of the demo repository (all embeddings cached, so this measures pipeline overhead):

| Run | Total | Git history | Chunks + embed + index | Verify |
|---|---|---|---|---|
| Before | 33.1 s | 8.8 s | 20.9 s | 2.1 s |
| After (3 runs) | 47.7 s* / **19.0 s** / **15.7 s** | 2.6–4.1 s | 8.3–11.0 s | 2.0–3.2 s |

\* The first run spent 30.2 s unpacking the ZIP ("preparing"); repeats took 0.1–0.5 s for the same step, so it is
treated as a one-off disk/antivirus stall. Typical warm import: **about 50% faster**. Script: `scripts/measure_ingestion.py`.

**Public GitHub import through the UI** (`frontend/e2e/github.spec.ts`, passed): URL → branch list → import with
issues → live indexing → explorer at snapshot `e347fb5e93` (98 files) → 150 commits in Git history → issues/PRs tab.
The final run took 195 s of indexing (cached embeddings from the earlier attempt; `git_and_issues` 74.5 s,
embed + index 97.9 s). It imported **100 GitHub items (9 issues, 91 PRs)** without a token. Detail calls stopped at
the unauthenticated budget, with the warning *"GitHub API budget low … comments/commits/reviews were not fetched for
75 item(s)"*. 18 chunks were excluded by NVIDIA content screening and reported. A second bug was found and fixed here:
when GitHub's 60 requests/hour limit was hit, all issues were discarded silently. Now the import is budget-aware,
keeps partial results and shows the warning in the indexing log (`tests/test_github_budget.py`).

Cold import (no cached embeddings), public GitHub `encode/httpx` @ `e347fb5e`: 98 files, 2,152 chunks, 1,297 symbols,
150 commits in **256 s** total (embed + index 181 s, Git + issues 33 s). There is no pre-change cold baseline for
this repository: its first attempt was cancelled before these changes and the second failed on the content-screening
bug above.

## 4. Lighthouse (production build, Microsoft Edge, Lighthouse 13.8.0)

`frontend/scripts/lighthouse.mjs` runs Edge on a debugging port with a throwaway profile and lets Lighthouse attach.
Headless Edge produced intermittent `NO_NAVSTART` trace errors on this machine, so a visible Edge window is used.
Workspace pages are measured with a session cookie for a new, empty account.

Changes made from the first measurement:

- The app shell no longer waits for `/api/auth/me` before rendering. Mobile dashboard LCP went from 5.3 s to 0.9 s;
  invalid sessions still go to `/login` through the global 401 handler.
- WebGL starts when the browser is idle.
- Phones with "Auto" 3D quality get the static Neural Core rendering. A 3D quality can be chosen explicitly in
  Settings.

| Page | Desktop: first → final | Mobile (simulated slow 4G, 4× CPU): first → final |
|---|---|---|
| Landing | 87 → 88 (98 in another run) | 76 → **89** |
| Login | 96 → 98 | 84 → **89** |
| Dashboard | 96 → 99 | 62 → **77** (LCP 5.3 s → 0.9 s) |
| Chat | 98 → 100 | 79 → 83 |
| Explorer | 99 → 100 | 83 → 83 |

Accessibility is **100** on every page and form factor. Best practices are 100, except Login at 96 (an entry in
Chrome's Issues panel). Final CLS ≤ 0.013 everywhere. The remaining mobile cost is JavaScript execution (TBT
0.4–1.1 s): React and Next.js plus the page code, under 4× CPU throttling. Back/forward cache is disabled on purpose,
because pages are served `Cache-Control: private, no-store`. Scores vary by roughly ±10 between runs on this machine
(landing desktop measured 87, 98 and 88), so treat them as indicative. Results: `data/e2e/lighthouse/`.
