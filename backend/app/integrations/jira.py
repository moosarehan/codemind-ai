"""Optional Jira Cloud REST integration (read-only).

Configured either globally (JIRA_BASE_URL / JIRA_EMAIL / JIRA_API_TOKEN) or per user (encrypted
credential). When Jira is not connected, everything else keeps working; this module is simply
not called. Only https base URLs on *.atlassian.net are accepted (SSRF protection).
"""
from __future__ import annotations

from urllib.parse import urlparse

import httpx


class JiraError(RuntimeError):
    pass


def validate_jira_url(url: str) -> str:
    p = urlparse(url or "")
    if p.scheme != "https" or not (p.hostname or "").endswith(".atlassian.net") or p.path not in ("", "/"):
        raise JiraError("Jira base URL must be https://<site>.atlassian.net")
    return f"https://{p.hostname}"


class JiraIssueLoader:
    def __init__(self, base_url: str, email: str, api_token: str, timeout: float = 30):
        self.base = validate_jira_url(base_url)
        self._http = httpx.Client(base_url=self.base, auth=(email, api_token), timeout=timeout,
                                  headers={"Accept": "application/json"}, follow_redirects=False)

    def load(self, project_key: str, max_items: int = 200) -> list[dict]:
        if not project_key.replace("_", "").isalnum():
            raise JiraError("Invalid Jira project key")
        out: list[dict] = []
        start = 0
        while len(out) < max_items:
            r = self._http.get("/rest/api/3/search", params={
                "jql": f"project = {project_key} ORDER BY updated DESC", "startAt": start, "maxResults": 50,
                "fields": "summary,description,status,labels,created,updated,comment"})
            if r.status_code in (401, 403):
                raise JiraError("Jira rejected the credentials")
            if r.status_code >= 400:
                raise JiraError(f"Jira API error {r.status_code}")
            data = r.json()
            issues = data.get("issues") or []
            for it in issues:
                f = it.get("fields") or {}
                out.append({
                    "provider": "JIRA", "external_id": it.get("key"), "number": None, "title": f.get("summary") or "",
                    "body": _adf_text(f.get("description"))[:20000], "state": (f.get("status") or {}).get("name"),
                    "labels": f.get("labels") or [], "url": f"{self.base}/browse/{it.get('key')}",
                    "comments": [{"author": (c.get("author") or {}).get("displayName"), "body": _adf_text(c.get("body"))[:4000]}
                                 for c in ((f.get("comment") or {}).get("comments") or [])[:20]],
                    "linked_commits": [], "created_at": f.get("created"), "updated_at": f.get("updated")})
            start += len(issues)
            if not issues or start >= data.get("total", 0):
                break
        return out[:max_items]


def _adf_text(node) -> str:
    """Flatten Atlassian Document Format to plain text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        if node.get("type") == "text":
            return node.get("text", "")
        sep = "\n" if node.get("type") in ("paragraph", "heading", "listItem", "codeBlock") else ""
        return "".join(_adf_text(c) for c in node.get("content") or []) + sep
    if isinstance(node, list):
        return "".join(_adf_text(c) for c in node)
    return ""
