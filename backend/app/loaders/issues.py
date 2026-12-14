"""Issue / pull-request loaders.

* GitHubIssueLoader - GitHub REST API (issues, PRs, comments, review comments) using the user's
  authorized token (or unauthenticated for public repositories, subject to GitHub rate limits).
* LocalIssueExportLoader - a documented, repository-local issue export
  (``.codemind/issues.json``) so offline repositories (like the demo) can ship issue records.
* JiraIssueLoader lives in integrations/jira.py and is optional.
"""
from __future__ import annotations

import json
from pathlib import Path

from app.integrations.github import GitHubClient

LOCAL_EXPORT_PATHS = (".codemind/issues.json",)


def load_local_issue_export(repo_root: Path) -> dict:
    for rel in LOCAL_EXPORT_PATHS:
        p = repo_root / rel
        if p.is_file() and not p.is_symlink() and p.stat().st_size < 5 * 1024 * 1024:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                return {"issues": [], "pull_requests": [], "error": f"{rel} is not valid JSON"}
            issues = []
            for it in data.get("issues", [])[:2000]:
                if not isinstance(it, dict) or "title" not in it:
                    continue
                issues.append({"provider": "LOCAL", "external_id": f"#{it.get('number', it.get('id'))}",
                               "number": it.get("number"), "title": str(it["title"])[:1000], "body": str(it.get("body") or "")[:20000],
                               "state": it.get("state"), "labels": [str(x) for x in it.get("labels") or []][:20],
                               "url": None, "comments": [c for c in it.get("comments") or [] if isinstance(c, dict)][:50],
                               "linked_commits": [str(x) for x in it.get("linked_commits") or []][:50],
                               "created_at": it.get("created_at"), "updated_at": it.get("updated_at"), "source_file": rel})
            prs = []
            for it in data.get("pull_requests", [])[:2000]:
                if not isinstance(it, dict) or "title" not in it or "number" not in it:
                    continue
                prs.append({"provider": "LOCAL", "number": int(it["number"]), "external_id": f"PR #{it['number']}",
                            "title": str(it["title"])[:1000], "body": str(it.get("body") or "")[:20000],
                            "state": it.get("state"), "url": None, "merged_at": it.get("merged_at"),
                            "commits": [str(x) for x in it.get("commits") or []][:100],
                            "linked_commits": [str(x) for x in it.get("commits") or []][:100],
                            "review_comments": [c for c in it.get("review_comments") or [] if isinstance(c, dict)][:50]})
            return {"issues": issues, "pull_requests": prs, "source": rel}
    return {"issues": [], "pull_requests": []}


class GitHubIssueLoader:
    def __init__(self, owner: str, repo: str, token: str | None):
        self.client = GitHubClient(token)
        self.owner, self.repo = owner, repo

    def load(self, max_items: int = 200) -> dict:
        return self.client.issues_and_pulls(self.owner, self.repo, max_items=max_items)
