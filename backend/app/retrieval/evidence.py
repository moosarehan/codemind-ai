"""Evidence records: the only things answers may cite.

Every evidence item carries provenance (source type, file + line range / page / commit / issue,
snapshot, chunk id) produced by retrieval code - never by the LLM. The generator cites evidence
by id ([E3]); citations are then validated deterministically against this registry.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Evidence(BaseModel):
    evidence_id: str = ""
    source_type: str
    retrieval_method: str
    content: str
    chunk_id: str | None = None
    snapshot_id: str | None = None
    file_path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    page_number: int | None = None
    commit_sha: str | None = None
    symbol: str | None = None
    qualified_symbol: str | None = None
    source_url: str | None = None
    score: float | None = None
    rank: int | None = None
    query: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @property
    def dedupe_key(self) -> str:
        if self.chunk_id:
            return f"chunk:{self.chunk_id}"
        return f"{self.source_type}:{self.file_path}:{self.start_line}:{self.end_line}:{self.commit_sha}:{self.symbol}:{hash(self.content[:200])}"

    def label(self) -> str:
        st = self.source_type
        if st in ("GIT_HISTORY",):
            kind = self.metadata.get("chunk_kind", "commit")
            base = f"Commit {self.commit_sha[:10] if self.commit_sha else '?'}"
            return base + (f" - diff of {self.file_path}" if kind in ("diff", "diff_hunk") and self.file_path else "")
        if st in ("ISSUE", "PULL_REQUEST"):
            return f"{'Pull request' if st == 'PULL_REQUEST' else 'Issue'} {self.symbol or ''}".strip()
        if st == "DEPENDENCY":
            return f"Dependency graph: {self.qualified_symbol or self.symbol or ''}" + (
                f" ({self.file_path}:{self.start_line})" if self.file_path and self.start_line else "")
        if st == "REPOSITORY_STATS":
            return "Repository statistics (CodeMind index)"
        if self.page_number and not self.start_line:
            return f"{self.file_path}, page {self.page_number}"
        if self.file_path and self.start_line:
            return f"{self.file_path}, lines {self.start_line}-{self.end_line}"
        return self.file_path or st

    def citation_type(self) -> str:
        st = self.source_type
        kind = self.metadata.get("chunk_kind", "")
        if st == "GIT_HISTORY":
            return "git_diff" if kind in ("diff", "diff_hunk") else "git_commit"
        if st == "ISSUE":
            return "jira_issue" if self.metadata.get("provider") == "JIRA" else "github_issue" if self.metadata.get("provider") == "GITHUB" else "issue"
        if st == "PULL_REQUEST":
            return "pull_request"
        if st == "DEPENDENCY":
            return "dependency"
        if st == "REPOSITORY_STATS":
            return "repository_statistics"
        if self.page_number and not self.start_line:
            return "pdf_page"
        if st in ("DOCUMENTATION", "API_SPECIFICATION"):
            return "documentation"
        return "source_code"

    def prompt_block(self, max_chars: int = 6000) -> str:
        """Render as an untrusted, delimited data block for prompts."""
        body = self.content[:max_chars]
        # Neutralize delimiter spoofing inside repository content.
        body = body.replace("</evidence>", "</evidence_>").replace("<evidence", "<evidence_")
        loc = self.label()
        return (f'<evidence id="{self.evidence_id}" type="{self.source_type}" source="{loc}">\n'
                f"{body}\n</evidence>")


def chunk_to_evidence(chunk, method: str, score: float | None = None, rank: int | None = None, query: str | None = None) -> Evidence:
    return Evidence(
        source_type=chunk.source_type, retrieval_method=method, content=chunk.content, chunk_id=chunk.id,
        snapshot_id=chunk.snapshot_id, file_path=chunk.file_path, start_line=chunk.start_line, end_line=chunk.end_line,
        page_number=chunk.page_number, commit_sha=chunk.commit_sha, symbol=chunk.symbol_name,
        qualified_symbol=chunk.qualified_symbol_name, source_url=chunk.source_url, score=score, rank=rank, query=query,
        metadata={"chunk_kind": chunk.chunk_kind, "language": chunk.language, "parent_chunk_id": chunk.parent_chunk_id,
                  "fallback_parsed": chunk.fallback_parsed, **({"provider": (chunk.meta or {}).get("provider")} if chunk.meta else {})},
    )


def assign_ids(items: list[Evidence], existing: dict[str, dict]) -> list[Evidence]:
    """Assign stable E-numbers continuing after those already in the registry; dedupe against it."""
    known = {Evidence(**e).dedupe_key: k for k, e in existing.items()}
    n = max([int(k[1:]) for k in existing if k[1:].isdigit()] or [0])
    out = []
    for ev in items:
        key = ev.dedupe_key
        if key in known:
            continue
        n += 1
        ev.evidence_id = f"E{n}"
        known[key] = ev.evidence_id
        out.append(ev)
    return out
