"""Live E2E: import a pinned public GitHub repository through the API and verify indexing,
Git history, GitHub issue/PR import and SHA-pinned citations.

Usage: backend\\.venv\\Scripts\\python.exe scripts\\e2e_public_github.py [--fixture httpx]

The clone uses the branch tip; the check fails if the tip no longer matches the pinned SHA in
datasets/fixtures/public_repositories.json (update the pin after reviewing the new commit).
GitHub issues are fetched without a token (public API, 60 requests/hour), so --max-issues is small.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from e2e_api import ask, check, checks, wait_job  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--fixture", default="httpx")
    ap.add_argument("--max-issues", type=int, default=15)
    ap.add_argument("--history-depth", type=int, default=150)
    args = ap.parse_args()
    fx = next(r for r in json.loads((ROOT / "datasets/fixtures/public_repositories.json").read_text())["repositories"]
              if r["fixture"] == args.fixture)
    c = httpx.Client(base_url=args.base, timeout=180)
    t0 = time.time()

    email = f"gh-e2e-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/auth/register", json={"email": email, "password": "E2e-password-123", "display_name": "GH E2E"})
    check("register", r.status_code == 201, r.text[:200])
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    ws = r.json()["default_workspace_id"]

    r = c.get("/api/repositories/github/branches", params={"url": fx["url"]})
    if r.status_code == 200:
        names = [b["name"] for b in r.json()["branches"]]
        check("list remote branches", fx["branch"] in names, names[:10])

    r = c.post("/api/repositories/connect-github", json={
        "workspace_id": ws, "url": fx["url"], "branch": fx["branch"], "name": fx["fixture"],
        "external_processing_consent": True, "import_github_issues": True,
        "max_issues": args.max_issues, "history_depth": args.history_depth})
    check("connect-github accepted", r.status_code == 202, r.text[:300])
    body = r.json()
    repo_id, job_id = body["repository"]["id"], body["job_id"]
    job = wait_job(c, job_id, timeout=4 * 3600)
    check("indexing succeeded", job["status"] == "SUCCEEDED", job.get("error") or job.get("message"))

    repo = c.get(f"/api/repositories/{repo_id}").json()
    snaps = c.get(f"/api/repositories/{repo_id}/snapshots").json()
    sha = next((x.get("commit_sha") for x in snaps if x.get("active")), None)
    check("snapshot commit matches pinned SHA", sha == fx["commit_sha"], sha)
    stats = c.get(f"/api/repositories/{repo_id}/statistics").json()
    print("   stats:", json.dumps(stats)[:400])
    commits = c.get(f"/api/repositories/{repo_id}/commits").json()
    n_commits = commits.get("total", len(commits.get("items", [])))
    check("git history indexed", n_commits > 0, n_commits)
    issues = c.get(f"/api/repositories/{repo_id}/issues").json()
    n_iss, n_pr = len(issues["issues"]), len(issues["pull_requests"])
    print(f"   issues={n_iss} pull_requests={n_pr}")
    check("GitHub issues/PRs imported", n_iss + n_pr > 0, (n_iss, n_pr))

    r = c.post("/api/conversations", json={"repository_id": repo_id, "title": "gh e2e"})
    thread = r.json()["thread_id"]
    res = ask(c, thread, "Where is the HTTP client's request timeout configured, and which class holds it?")
    cits = res["citations"]
    check("answer has citations", len(cits) > 0)
    urls = [x.get("source_url") for x in cits if x.get("source_url")]
    check("citation URLs pinned to indexed SHA", bool(urls) and all(sha and sha in u for u in urls), urls[:3])

    ok = all(x["passed"] for x in checks)
    out = ROOT / "data" / "e2e" / f"public_github_{int(time.time())}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"fixture": fx, "repository_id": repo_id, "seconds": round(time.time() - t0),
                               "checks": checks, "statistics": stats}, indent=2))
    print(f"{sum(x['passed'] for x in checks)}/{len(checks)} checks passed -> {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
