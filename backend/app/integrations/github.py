"""GitHub REST API client (read-only) and OAuth helpers.

Tokens are only ever held in memory for the duration of a request/job; they are stored encrypted
in SQLite and never sent to the frontend, prompts, logs or Qdrant. Requested OAuth scope is the
minimum needed to read private repositories, issues and pull requests (``repo``; GitHub's classic
OAuth has no narrower read-only private repository scope - a fine-grained PAT or GitHub App with
read-only Contents/Issues/Pull requests/Metadata permissions is the least-privilege alternative).
"""
from __future__ import annotations

import secrets
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)
API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


class GitHubClient:
    def __init__(self, token: str | None = None, timeout: float = 30):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "codemind-ai"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(base_url=API, headers=headers, timeout=timeout, follow_redirects=False)
        self.remaining: int | None = None  # GitHub X-RateLimit-Remaining from the last response
        self.notes: list[str] = []

    def close(self) -> None:
        self._http.close()

    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        r = self._http.get(path, params=params)
        rem = r.headers.get("X-RateLimit-Remaining")
        if rem is not None and rem.isdigit():
            self.remaining = int(rem)
        if r.status_code == 401:
            raise GitHubError("GitHub rejected the credentials")
        if r.status_code == 403 and r.headers.get("X-RateLimit-Remaining") == "0":
            raise GitHubError("GitHub API rate limit exceeded")
        if r.status_code == 404:
            raise GitHubError("GitHub resource not found or not accessible")
        if r.status_code >= 400:
            raise GitHubError(f"GitHub API error {r.status_code}")
        return r

    def _paged(self, path: str, params: dict, max_items: int) -> list[dict]:
        out: list[dict] = []
        page = 1
        while len(out) < max_items:
            r = self._get(path, {**params, "per_page": 100, "page": page})
            items = r.json()
            if not isinstance(items, list) or not items:
                break
            out.extend(items)
            if len(items) < 100:
                break
            page += 1
        return out[:max_items]

    def user(self) -> dict:
        return self._get("/user").json()

    def repo(self, owner: str, repo: str) -> dict:
        return self._get(f"/repos/{owner}/{repo}").json()

    def _budget_ok(self, reserve: int = 5) -> bool:
        return self.remaining is None or self.remaining > reserve

    def issues_and_pulls(self, owner: str, repo: str, max_items: int = 200) -> dict:
        """Issues and PRs within the API budget. Without a token GitHub allows 60 requests/hour, so per-item detail
        calls (comments, PR commits/reviews) stop before the budget runs out and a rate limit hit while listing keeps
        the items already fetched. Every reduction is reported in ``notes``."""
        raw: list[dict] = []
        page = 1
        while len(raw) < max_items:
            try:
                items = self._get(f"/repos/{owner}/{repo}/issues", {"state": "all", "sort": "updated", "per_page": 100, "page": page}).json()
            except GitHubError as exc:
                if not raw:
                    raise
                self.notes.append(f"Issue listing stopped early ({exc}); {len(raw)} items kept.")
                break
            if not isinstance(items, list) or not items:
                break
            raw.extend(items)
            if len(items) < 100:
                break
            page += 1
        raw = raw[:max_items]
        issues, prs = [], []
        skipped_details = 0
        for it in raw:
            comments = []
            wants_detail = bool(it.get("comments")) or "pull_request" in it
            if wants_detail and not self._budget_ok():
                skipped_details += 1
                it = {**it, "comments": 0, "_no_detail": True}
            if it.get("comments"):
                try:
                    comments = [{"author": (c.get("user") or {}).get("login"), "body": (c.get("body") or "")[:4000],
                                 "created_at": c.get("created_at")}
                                for c in self._paged(f"/repos/{owner}/{repo}/issues/{it['number']}/comments", {}, 30)]
                except GitHubError:
                    comments = []
            base = {"provider": "GITHUB", "number": it["number"], "title": it.get("title") or "",
                    "body": (it.get("body") or "")[:20000], "state": it.get("state"), "url": it.get("html_url"),
                    "labels": [lb.get("name") for lb in it.get("labels") or [] if isinstance(lb, dict)],
                    "comments": comments, "created_at": it.get("created_at"), "updated_at": it.get("updated_at")}
            if "pull_request" in it:
                commits, reviews = [], []
                try:
                    if it.get("_no_detail"):
                        raise GitHubError("skipped: API budget")
                    commits = [c["sha"] for c in self._paged(f"/repos/{owner}/{repo}/pulls/{it['number']}/commits", {}, 100)]
                    reviews = [{"author": (c.get("user") or {}).get("login"), "body": (c.get("body") or "")[:4000],
                                "path": c.get("path"), "line": c.get("line")}
                               for c in self._paged(f"/repos/{owner}/{repo}/pulls/{it['number']}/comments", {}, 50)]
                except GitHubError:
                    pass
                prs.append({**base, "external_id": f"PR #{it['number']}", "merged_at": (it.get("pull_request") or {}).get("merged_at"),
                            "commits": commits, "linked_commits": commits, "review_comments": reviews})
            else:
                issues.append({**base, "external_id": f"#{it['number']}", "linked_commits": []})
        if skipped_details:
            self.notes.append(f"GitHub API budget low (remaining {self.remaining}); comments/commits/reviews were not fetched "
                              f"for {skipped_details} item(s). Connect a GitHub token for complete issue data.")
        return {"issues": issues, "pull_requests": prs, "notes": list(self.notes)}


def oauth_authorize_url(state: str) -> str:
    s = get_settings()
    if not s.github_client_id:
        raise GitHubError("GitHub OAuth is not configured (GITHUB_CLIENT_ID)")
    return "https://github.com/login/oauth/authorize?" + urlencode({
        "client_id": s.github_client_id, "redirect_uri": s.github_oauth_redirect_url, "scope": "repo read:user",
        "state": state, "allow_signup": "false"})


def oauth_exchange_code(code: str) -> dict:
    s = get_settings()
    if not (s.github_client_id and s.github_client_secret):
        raise GitHubError("GitHub OAuth is not configured")
    r = httpx.post("https://github.com/login/oauth/access_token", timeout=30,
                   headers={"Accept": "application/json"},
                   data={"client_id": s.github_client_id, "client_secret": s.github_client_secret, "code": code,
                         "redirect_uri": s.github_oauth_redirect_url})
    data = r.json() if r.status_code == 200 else {}
    if "access_token" not in data:
        raise GitHubError("GitHub OAuth code exchange failed")
    return {"access_token": data["access_token"], "scope": data.get("scope", "")}


def new_oauth_state() -> str:
    return secrets.token_urlsafe(24)
