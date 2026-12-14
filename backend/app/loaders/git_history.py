"""GitHistoryLoader: commits, parents, dates, messages, modified files, renames and diffs.

Uses the hardened ``run_git`` wrapper (no hooks, no external diff/textconv). History is bounded by
MAX_GIT_COMMITS; a shallow clone or the limit being reached is recorded as truncated history.
Each commit and each file diff becomes a separate searchable record (see git_chunker.py).
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from app.ingestion.git_importer import has_git_history, is_shallow, run_git

_ISSUE_REF = re.compile(r"(?:(?<=\s)|^|\()(#\d+|[A-Z][A-Z0-9]+-\d+)\b")
SEP = "\x1e"
FS = "\x1f"
MAX_FILE_DIFF_CHARS = 60_000


def _parse_date(s: str) -> str | None:
    try:
        return datetime.fromisoformat(s.strip()).isoformat()
    except ValueError:
        return None


def load_git_history(repo_dir: Path, max_commits: int, since_sha: str | None = None,
                     include_diffs: bool = True) -> dict:
    """Return {'available': bool, 'commits': [...], 'truncated': bool, 'note': str}."""
    if not has_git_history(repo_dir):
        return {"available": False, "commits": [], "truncated": False,
                "note": "No usable Git history is available for this repository (e.g. a ZIP upload without a .git directory)."}
    fmt = FS.join(["%H", "%P", "%an", "%ae", "%aI", "%cI", "%B"]) + SEP
    rev = f"{since_sha}..HEAD" if since_sha else "HEAD"
    log_proc = run_git(["log", "--no-color", f"--max-count={max_commits}", f"--format={fmt}", rev], cwd=repo_dir,
                       timeout=600, check=False)
    if log_proc.returncode != 0:
        if since_sha:  # previous SHA no longer reachable (force push / shallow); load fresh
            return load_git_history(repo_dir, max_commits, None, include_diffs)
        return {"available": False, "commits": [], "truncated": False,
                "note": "Git history could not be read from this repository."}
    commits = []
    for rec in log_proc.stdout.split(SEP):
        rec = rec.strip("\n")
        if not rec.strip():
            continue
        parts = rec.split(FS)
        if len(parts) < 7:
            continue
        sha, parents, an, ae, ad, cd, msg = parts[:7]
        commits.append({"sha": sha.strip(), "parents": parents.split() if parents.strip() else [], "author_name": an,
                        "author_email": ae, "authored_at": _parse_date(ad), "committed_at": _parse_date(cd),
                        "message": msg.strip(), "issue_refs": sorted(set(_ISSUE_REF.findall(msg)))[:20], "files": []})
    # Each commit needs several short `git` processes; process start-up dominates on Windows, so read commits in
    # parallel threads (results keep their original order).
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(8, max(1, len(commits)))) as pool:
        for c, files in zip(commits, pool.map(lambda c: _commit_files(repo_dir, c["sha"], include_diffs), commits)):
            c["files"] = files
    for c in commits:
        c["insertions"] = sum(f["additions"] for f in c["files"])
        c["deletions"] = sum(f["deletions"] for f in c["files"])
    shallow = is_shallow(repo_dir)
    total = run_git(["rev-list", "--count", "HEAD"], cwd=repo_dir, timeout=120, check=False).stdout.strip()
    truncated = shallow or (total.isdigit() and int(total) > len(commits) and not since_sha)
    note = None
    if truncated:
        note = (f"Git history is limited to the most recent {len(commits)} commits"
                + (" (shallow clone)" if shallow else f" of {total}") + "; older history was not indexed.")
    return {"available": True, "commits": commits, "truncated": bool(truncated), "note": note}


def _commit_files(repo_dir: Path, sha: str, include_diffs: bool) -> list[dict]:
    stat = run_git(["show", "--no-color", "--no-ext-diff", "--no-textconv", "-M", "--format=", "--numstat", "-z", sha],
                   cwd=repo_dir, timeout=120, check=False)
    status = run_git(["show", "--no-color", "--no-ext-diff", "--no-textconv", "-M", "--format=", "--name-status", sha],
                     cwd=repo_dir, timeout=120, check=False)
    files: dict[str, dict] = {}
    for line in status.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        code = parts[0][:1]
        if code == "R" and len(parts) >= 3:
            files[parts[2]] = {"path": parts[2], "old_path": parts[1], "change_type": "R", "additions": 0, "deletions": 0}
        else:
            files[parts[1]] = {"path": parts[1], "old_path": None, "change_type": code, "additions": 0, "deletions": 0}
    # numstat -z: "add\tdel\tpath\0" or for renames "add\tdel\t\0old\0new\0"
    tokens = stat.stdout.split("\0")
    i = 0
    while i < len(tokens):
        tok = tokens[i].lstrip("\n")
        if not tok:
            i += 1
            continue
        fields = tok.split("\t")
        if len(fields) == 3:
            add, dele, path = fields
            if path == "" and i + 2 < len(tokens):
                path = tokens[i + 2]
                i += 2
            f = files.get(path)
            if f:
                f["additions"] = int(add) if add.isdigit() else 0
                f["deletions"] = int(dele) if dele.isdigit() else 0
        i += 1
    if include_diffs:
        for f in list(files.values())[:100]:
            if f["change_type"] == "D":
                continue
            d = run_git(["show", "--no-color", "--no-ext-diff", "--no-textconv", "-M", "--format=", "--unified=3", sha,
                         "--", f["path"]], cwd=repo_dir, timeout=120, check=False)
            diff = d.stdout
            # drop the "diff --git" / index header lines but keep ---/+++ and hunks
            lines = [ln for ln in diff.split("\n") if not ln.startswith(("diff --git", "index ", "similarity index"))]
            text = "\n".join(lines).strip()
            if "Binary files" in text[:300]:
                text = "(binary file changed)"
            f["diff"] = text[:MAX_FILE_DIFF_CHARS]
    return list(files.values())
