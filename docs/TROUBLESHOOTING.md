# Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `/ready` shows `nvidia.llm_ok=false` with HTTP 410 "end of life" | The configured model was retired. The originally specified `nvidia/nemotron-3-super-120b-a12b` and `nvidia/llama-nemotron-embed-1b-v2` both return 410 since late 2026; the defaults are their successors `nvidia/nemotron-3.5-super-vl-120b-a12b` and `nvidia/nemotron-3.5-embed-1b`. List what your key can use: `Invoke-RestMethod https://integrate.api.nvidia.com/v1/models -Headers @{Authorization="Bearer $env:NVIDIA_API_KEY"}` |
| `ProviderAuthError` / 401 | Wrong or missing `NVIDIA_API_KEY` in `.env`; restart API and worker after editing. |
| `ProviderQuotaError` / 429 | Account rate limit or credits exhausted. Lower `NVIDIA_MAX_CONCURRENT_REQUESTS`, set `NVIDIA_REQUESTS_PER_MINUTE`, reduce `NVIDIA_EMBEDDING_BATCH_SIZE`. Retries honour `Retry-After`. |
| Changed `DENSE_EMBEDDING_MODEL` and chat says "re-index required" | Vectors from different models are never mixed: each model+dimension uses its own Qdrant collection. Use **Refresh** (or `POST /api/repositories/{id}/refresh` with `reindex=true`) to rebuild. |
| API/worker take minutes to start | Measured here: native DLL loads (grpc, onnxruntime, torch) from an HDD under Windows Defender real-time scanning. Startup completes; it is just slow. Putting the project and venv on an SSD helps. Whether to add an antivirus exclusion is your decision. |
| PDF/DOCX indexing very slow | Docling loads torch layout/table models. On an 8 GB machine with an HDD conversion took ~14 min for two small documents when memory was contended. Conversion runs in a child process with a timeout (`420 s + 300 s/doc`); results are cached by content hash in `data\cache\docling`; a timed-out document is marked `LOAD_FAILED` and indexing continues. Close other memory-heavy programs or set `DOCLING_ENABLE_OCR=false` (default). |
| `database is locked` warnings in the worker log | Transient SQLite write contention; claims are retried on the next poll and busy timeout is `SQLITE_BUSY_TIMEOUT_MS`. Keep `data\` on a local disk. |
| Indexing job stuck after a crash | Jobs hold a lease (`INDEXING_JOB_LEASE_SECONDS`, default 300). After the lease expires any worker re-claims it (attempt counter increments, up to `INDEXING_MAX_ATTEMPTS`). Partial snapshot data is cleaned before the retry. |
| Upload rejected "path traversal" / "absolute path" | The archive contains unsafe entry names (ZIP Slip). Re-create the archive from the project folder. Symlinks inside archives are skipped and reported. |
| GitHub import "not accessible" | Private repository without a credential, wrong URL, or branch missing. Add a fine-grained read-only token on the Import page. Only `https://github.com/<owner>/<repo>` URLs are accepted (`GIT_ALLOWED_HOSTS`). |
| Git history "unavailable" | ZIP uploads only have history if the archive includes the `.git` folder (zip the folder itself, not just its files). |
| Monaco editor blank | Hard-refresh the browser; Monaco is bundled locally (no CDN) and needs the worker file served by Vite. |
| Frontend 401 loops | The session token lives in `sessionStorage`; logging out or session expiry (`SESSION_TTL_HOURS`) clears it. |
| `symlink` warning from Hugging Face on Windows | Harmless; the model cache falls back to copies. Enable Developer Mode to allow symlinks. |
