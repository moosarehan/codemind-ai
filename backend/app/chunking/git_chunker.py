"""Strategy F: Git history chunking (commit metadata chunks + per-file diff / hunk chunks) and
issue / pull-request chunks."""
from __future__ import annotations

import re

from app.core.config import get_settings
from app.ingestion.secret_scanner import redact_text
from app.loaders.base import ChunkDraft, estimate_tokens

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")
MAX_DIFF_CHARS = 60_000


def commit_metadata_chunk(c: dict, web_base: str | None) -> ChunkDraft:
    files = c.get("files") or []
    file_lines = [f"  {f['change_type']} {f['path']}" + (f" (from {f['old_path']})" if f.get("old_path") else "")
                  + f" (+{f.get('additions', 0)} -{f.get('deletions', 0)})" for f in files[:60]]
    if len(files) > 60:
        file_lines.append(f"  ... and {len(files) - 60} more files")
    refs = c.get("issue_refs") or []
    content = (
        f"commit {c['sha']}\n"
        f"Parents: {' '.join(p[:12] for p in c.get('parents') or []) or '(root commit)'}\n"
        f"Author: {c.get('author_name') or 'unknown'}\n"
        f"Date: {c.get('committed_at') or ''}\n\n"
        f"{c['message'].strip()}\n\n"
        f"Files changed ({len(files)}):\n" + "\n".join(file_lines)
        + (f"\nReferenced issues: {', '.join(refs)}" if refs else "")
    )
    content, _ = redact_text(content)
    url = f"{web_base}/commit/{c['sha']}" if web_base else None
    return ChunkDraft(source_type="GIT_HISTORY", chunk_kind="commit", content=content,
                      context_header=f"Git commit {c['sha'][:12]}: {c['message'].strip().splitlines()[0][:200] if c['message'].strip() else ''}",
                      commit_sha=c["sha"], symbol_name=c["sha"][:12], qualified_symbol_name=f"commit:{c['sha']}",
                      source_url=url, metadata={"files": [f["path"] for f in files][:200], "issue_refs": refs,
                                                "committed_at": c.get("committed_at")})


def diff_chunks(c: dict, web_base: str | None) -> list[ChunkDraft]:
    s = get_settings()
    out: list[ChunkDraft] = []
    subject = c["message"].strip().splitlines()[0][:200] if c["message"].strip() else ""
    for f in c.get("files") or []:
        diff = f.get("diff") or ""
        if not diff.strip():
            continue
        diff = diff[:MAX_DIFF_CHARS]
        diff, _ = redact_text(diff)
        header = (f"Git diff of {f['path']} in commit {c['sha'][:12]} ({f['change_type']})\n"
                  f"Commit message: {subject}")
        url = f"{web_base}/commit/{c['sha']}" if web_base else None
        if estimate_tokens(diff) <= s.code_chunk_max_tokens:
            out.append(ChunkDraft(source_type="GIT_HISTORY", chunk_kind="diff", content=diff, file_path=f["path"],
                                  context_header=header, commit_sha=c["sha"], symbol_name=c["sha"][:12],
                                  qualified_symbol_name=f"diff:{c['sha']}:{f['path']}", source_url=url,
                                  metadata={"change_type": f["change_type"], "old_path": f.get("old_path"),
                                            "hunks": _hunk_meta(diff)}))
            continue
        # split by hunks, grouping small hunks together
        lines = diff.split("\n")
        groups: list[list[str]] = [[]]
        tok = 0
        for line in lines:
            if line.startswith("@@") and groups[-1] and tok > s.code_chunk_target_tokens:
                groups.append([])
                tok = 0
            groups[-1].append(line)
            tok += estimate_tokens(line) + 1
        for gi, g in enumerate(groups):
            text = "\n".join(g)
            if estimate_tokens(text) > s.code_chunk_max_tokens:
                text = text[: s.code_chunk_max_tokens * 3]  # bounded hunk; the full diff remains in SQLite
            out.append(ChunkDraft(source_type="GIT_HISTORY", chunk_kind="diff_hunk", content=text, file_path=f["path"],
                                  context_header=header + f"\nHunk group {gi + 1} of {len(groups)}",
                                  commit_sha=c["sha"], symbol_name=c["sha"][:12],
                                  qualified_symbol_name=f"diff:{c['sha']}:{f['path']}", segment_index=gi,
                                  source_url=url, metadata={"change_type": f["change_type"], "hunks": _hunk_meta(text)}))
    return out


def _hunk_meta(diff: str) -> list[dict]:
    hunks = []
    for line in diff.split("\n"):
        m = _HUNK.match(line)
        if m:
            hunks.append({"old_start": int(m.group(1)), "new_start": int(m.group(3)),
                          "new_count": int(m.group(4) or 1), "context": m.group(5).strip()[:120]})
    return hunks[:50]


def issue_chunk(issue: dict, kind: str = "ISSUE") -> ChunkDraft:
    labels = ", ".join(issue.get("labels") or [])
    comments = issue.get("comments") or []
    comment_text = "\n\n".join(f"Comment by {c.get('author', 'unknown')}: {c.get('body', '')}" for c in comments[:20])
    ident = issue.get("external_id") or str(issue.get("number"))
    content = (f"{'Pull request' if kind == 'PULL_REQUEST' else 'Issue'} {ident}: {issue['title']}\n"
               f"State: {issue.get('state') or 'unknown'}" + (f"\nLabels: {labels}" if labels else "")
               + (f"\nLinked commits: {', '.join(issue.get('linked_commits') or [])}" if issue.get("linked_commits") else "")
               + f"\n\n{issue.get('body') or ''}" + (f"\n\n{comment_text}" if comment_text else ""))
    content, _ = redact_text(content)
    content = content[:12000]
    return ChunkDraft(source_type=kind, chunk_kind=kind.lower(), content=content,
                      context_header=f"{kind.replace('_', ' ').title()} {ident}: {issue['title'][:200]}",
                      symbol_name=str(ident), qualified_symbol_name=f"{kind.lower()}:{ident}",
                      source_url=issue.get("url"), metadata={"provider": issue.get("provider"), "state": issue.get("state"),
                                                             "linked_commits": issue.get("linked_commits") or []})
