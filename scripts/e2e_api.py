"""End-to-end demonstration against the RUNNING services (API on :8000, worker, Qdrant, NVIDIA).

Steps (Section 27 E2E list): register -> import repository (ZIP) -> wait for real indexing ->
general question (verify retrieval skipped, 0 Qdrant queries) -> repository question (verify
citations resolve to real files/lines) -> follow-up -> resume conversation (list messages) ->
dependency graph -> Git history -> refresh repository (incremental) -> verify updated index.

Usage:
    backend\\.venv\\Scripts\\python.exe scripts\\e2e_api.py [--base http://127.0.0.1:8000] [--zip data/demo/taskvault.zip]
Writes a JSON transcript to data/e2e/e2e_<timestamp>.json. Exit code 0 only if every check passed.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import uuid
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
checks: list[dict] = []


def check(name: str, ok: bool, detail=None) -> bool:
    checks.append({"check": name, "passed": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f" - {detail}" if detail and not ok else ""))
    return ok


def wait_job(c: httpx.Client, job_id: str, timeout: float = 3600) -> dict:
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        j = c.get(f"/api/jobs/{job_id}").json()
        msg = f"{j['status']} {j.get('stage')} {j.get('progress')}% {j.get('message')}"
        if msg != last:
            print("   job:", msg)
            last = msg
        if j["status"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            return j
        time.sleep(3)
    raise TimeoutError("indexing did not finish")


def ask(c: httpx.Client, thread_id: str, q: str) -> dict:
    t0 = time.time()
    r = c.post("/api/chat", json={"thread_id": thread_id, "message": q}, timeout=600)
    r.raise_for_status()
    res = r.json()
    rep = res["report"]
    print(f"   Q: {q}\n   -> {res['status']} in {time.time() - t0:.0f}s, route={'>'.join(rep['route'])}, "
          f"qdrant={rep['qdrant_queries']}, citations={len(res['citations'])}, ISUSE={rep['usefulness_score']}, "
          f"ISSUP={rep['grounding_label']}")
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--zip", default=str(ROOT / "data" / "demo" / "taskvault.zip"))
    args = ap.parse_args()
    c = httpx.Client(base_url=args.base, timeout=120)
    transcript: dict = {"started": time.time()}

    # 1. register
    email = f"e2e-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/auth/register", json={"email": email, "password": "E2e-password-123", "display_name": "E2E Tester"})
    check("register", r.status_code == 201, r.text[:200])
    token, ws = r.json()["access_token"], r.json()["default_workspace_id"]
    c.headers["Authorization"] = f"Bearer {token}"
    check("auth/me", c.get("/api/auth/me").json()["email"] == email)

    # 2. import repository (ZIP upload)
    with open(args.zip, "rb") as fh:
        r = c.post("/api/repositories/upload", data={"workspace_id": ws, "name": "taskvault", "external_processing_consent": "true"},
                   files={"file": ("taskvault.zip", fh, "application/zip")}, timeout=600)
    check("upload accepted", r.status_code == 202, r.text[:300])
    repo_id, job_id = r.json()["repository"]["id"], r.json()["job_id"]

    # 3. wait for actual indexing completion
    job = wait_job(c, job_id)
    check("indexing succeeded", job["status"] == "SUCCEEDED", job.get("error"))
    repo = c.get(f"/api/repositories/{repo_id}").json()
    snap = repo["active_snapshot"]
    check("snapshot published", snap and snap["status"] == "READY" and snap["chunk_count"] > 0, snap)
    check("git history available", repo["git_history_available"] and snap["commit_count"] >= 15, snap and snap["commit_count"])
    transcript["snapshot"] = snap
    tree = c.get(f"/api/repositories/{repo_id}/tree").json()
    paths = {f["path"] for f in tree["files"]}
    check("tree lists files", "backend/app/security.py" in paths, len(paths))

    conv = c.post("/api/conversations", json={"repository_id": repo_id, "title": "E2E"}).json()
    tid = conv["thread_id"]

    # 4-5. general question -> retrieval skipped
    g = ask(c, tid, "What is dependency injection?")
    rep = g["report"]
    check("general: retrieval skipped", rep["retrieval_required"] is False and rep["qdrant_queries"] == 0, rep["route"])
    check("general: no repository citations", len(g["citations"]) == 0)

    # 6-7. repository question -> citations resolve to real evidence
    a = ask(c, tid, "Where is token expiration validated in this repository?")
    check("repo: retrieval used", a["report"]["retrieval_required"] and a["report"]["qdrant_queries"] > 0)
    check("repo: has citations", len(a["citations"]) > 0)
    ok_cites = 0
    for cit in a["citations"]:
        if cit.get("file_path") and cit.get("start_line") and cit["source_type"] not in ("GIT_HISTORY", "DEPENDENCY"):
            f = c.get(f"/api/repositories/{repo_id}/file", params={"path": cit["file_path"], "snapshot_id": cit["snapshot_id"]})
            if f.status_code == 200 and cit["end_line"] <= f.json()["line_count"]:
                ok_cites += 1
    check("repo: file citations resolve to real file/line ranges", ok_cites > 0, ok_cites)
    check("repo: cites security.py", any(x.get("file_path") == "backend/app/security.py" for x in a["citations"]),
          [x["label"] for x in a["citations"]])

    # 8. follow-up
    f = ask(c, tid, "Which tests cover it?")
    check("follow-up contextualized", f["report"]["standalone_question"] != "Which tests cover it?", f["report"]["standalone_question"])
    check("follow-up cites tests", any("test" in (x.get("file_path") or "") for x in f["citations"]), [x["label"] for x in f["citations"]])

    # 9. resume conversation
    msgs = c.get(f"/api/conversations/{tid}/messages").json()
    check("resume: messages persisted", len([m for m in msgs if m["role"] == "user"]) == 3, len(msgs))
    convs = c.get("/api/conversations", params={"repository_id": repo_id}).json()
    check("conversation listed", any(x["thread_id"] == tid for x in convs["items"]))
    if msgs and msgs[-1].get("id"):
        rr = c.get(f"/api/reflection/{msgs[-1]['id']}")
        check("reflection report available", rr.status_code == 200 and "route" in rr.json())

    # 10. dependency graph
    syms = c.get(f"/api/repositories/{repo_id}/symbols", params={"q": "login_user"}).json()["items"]
    sym = next((s for s in syms if s["name"] == "login_user"), None)
    check("symbol search", sym is not None)
    if sym:
        d = c.get(f"/api/repositories/{repo_id}/dependencies", params={"symbol_id": sym["id"]}).json()
        check("dependency callers", any((x.get("symbol") or {}).get("name") == "login" for x in d["callers"]),
              [(x.get("symbol") or {}).get("qualified_name") for x in d["callers"]])
        check("impact analysis returns routes", any("POST /api/auth/login" in r["qualified_name"] for r in d["impact"]["exposed_routes"]))

    # 11. git history
    commits = c.get(f"/api/repositories/{repo_id}/commits").json()
    check("commit list", commits["total"] >= 15, commits["total"])
    fix = next((x for x in commits["items"] if "fixes #3" in x["message"]), None)
    check("fix commit present", fix is not None)
    if fix:
        det = c.get(f"/api/repositories/{repo_id}/commits", params={"sha": fix["sha"]}).json()
        check("commit diff + linked issue", any(fl["path"] == "backend/app/security.py" for fl in det["files"])
              and any(i["external_id"] == "#3" for i in det["related_issues"]), det.get("related_issues"))
    h = ask(c, tid, "Why was the token validation function changed?")
    check("git question uses history", any(x["source_type"] in ("GIT_HISTORY", "ISSUE", "PULL_REQUEST") for x in h["citations"]),
          [x["label"] for x in h["citations"]])

    # 12. refresh with a modified repository (incremental)
    buf = io.BytesIO()
    with zipfile.ZipFile(args.zip) as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item)
            if item.filename == "taskvault/backend/app/ratelimit.py":
                data += b'\n\ndef reset_limiter(limiter: "SlidingWindowLimiter") -> None:\n    """Clear all recorded hits (used by admin tooling)."""\n    limiter._hits.clear()\n'
            zout.writestr(item, data)
        zout.writestr("taskvault/docs/OPERATIONS.md", "# Operations\n\nRestart the API with `uvicorn app.main:create_app --factory`.\n")
    buf.seek(0)
    r = c.post(f"/api/repositories/{repo_id}/refresh", files={"file": ("taskvault.zip", buf, "application/zip")}, timeout=600)
    check("refresh accepted", r.status_code == 202, r.text[:200])
    job2 = wait_job(c, r.json()["job_id"])
    check("refresh succeeded", job2["status"] == "SUCCEEDED", job2.get("error"))
    stats = (job2.get("stats") or {})
    check("incremental: reused unchanged files", stats.get("reused_files", 0) > 30 and stats["counts"]["modified"] == 1
          and stats["counts"]["added"] == 1, {k: stats.get(k) for k in ("reused_files", "parsed_files", "counts", "embedding_cache_hits", "embedded")})
    repo2 = c.get(f"/api/repositories/{repo_id}").json()
    check("new snapshot active", repo2["active_snapshot"]["id"] != snap["id"])
    s2 = c.get(f"/api/repositories/{repo_id}/symbols", params={"q": "reset_limiter"}).json()["items"]
    check("updated index contains new symbol", any(s["name"] == "reset_limiter" for s in s2))
    old_conv = c.get(f"/api/conversations/{tid}").json()
    check("old conversation stays pinned to its snapshot", old_conv["snapshot_id"] == snap["id"] and not old_conv["is_latest_snapshot"])

    transcript.update(checks=checks, finished=time.time(), answers={"general": g["answer"][:1500], "repo": a["answer"][:3000],
                      "followup": f["answer"][:2000], "history": h["answer"][:2000]},
                      citations={"repo": a["citations"], "followup": f["citations"], "history": h["citations"]})
    out = ROOT / "data" / "e2e"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"e2e_{int(time.time())}.json"
    path.write_text(json.dumps(transcript, indent=2, default=str), encoding="utf-8")
    failed = [x for x in checks if not x["passed"]]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed. Transcript: {path}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
