"""GitHub issue import stays within the unauthenticated API budget and keeps partial results (no network)."""
from __future__ import annotations

import httpx
import pytest

from app.integrations.github import API, GitHubClient, GitHubError


def client(handler) -> GitHubClient:
    c = GitHubClient()
    c._http = httpx.Client(base_url=API, transport=httpx.MockTransport(handler))
    return c


def issue(n, comments=0, pr=False):
    it = {"number": n, "title": f"t{n}", "body": "b", "state": "open", "html_url": f"https://github.com/o/r/issues/{n}", "comments": comments}
    if pr:
        it["pull_request"] = {"merged_at": None}
    return it


def test_detail_calls_stop_when_budget_is_low():
    calls = []

    def h(req):
        calls.append(req.url.path)
        if req.url.path.endswith("/issues"):
            return httpx.Response(200, json=[issue(1, comments=3), issue(2, pr=True)], headers={"X-RateLimit-Remaining": "3"})
        return httpx.Response(200, json=[], headers={"X-RateLimit-Remaining": "2"})

    out = client(h).issues_and_pulls("o", "r", max_items=10)
    assert [i["external_id"] for i in out["issues"]] == ["#1"] and out["pull_requests"][0]["external_id"] == "PR #2"
    assert calls == ["/repos/o/r/issues"]  # no comment/commit/review calls under the reserve
    assert any("budget" in n for n in out["notes"])


def test_rate_limit_while_listing_keeps_partial_results():
    def h(req):
        if req.url.params.get("page") == "1":
            return httpx.Response(200, json=[issue(i) for i in range(1, 101)], headers={"X-RateLimit-Remaining": "50"})
        return httpx.Response(403, json={}, headers={"X-RateLimit-Remaining": "0"})

    out = client(h).issues_and_pulls("o", "r", max_items=300)
    assert len(out["issues"]) == 100 and any("stopped early" in n for n in out["notes"])


def test_rate_limit_on_first_page_raises():
    def h(req):
        return httpx.Response(403, json={}, headers={"X-RateLimit-Remaining": "0"})

    with pytest.raises(GitHubError):
        client(h).issues_and_pulls("o", "r")
