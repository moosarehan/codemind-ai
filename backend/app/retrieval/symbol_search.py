"""Exact symbol search (SQLite symbol index) and bounded source file range reads."""
from __future__ import annotations

from sqlalchemy import func, or_, select

from app.database.models import Chunk, RepositoryFile, Symbol
from app.database.session import session_scope
from app.ingestion.secret_scanner import redact_text
from app.ingestion.storage import read_blob
from app.retrieval.evidence import Evidence, chunk_to_evidence
from app.retrieval.hybrid import RetrievalScope

MAX_RANGE_LINES = 200


def find_symbols(snapshot_id: str, name: str, limit: int = 10) -> list[Symbol]:
    name = name.strip().strip("`()")
    if not name or len(name) > 300:
        return []
    with session_scope() as db:
        exact = db.scalars(select(Symbol).where(Symbol.snapshot_id == snapshot_id,
                                                or_(Symbol.name == name, Symbol.qualified_name == name))
                           .order_by(Symbol.symbol_type).limit(limit)).all()
        if exact:
            return list(exact)
        suffix = db.scalars(select(Symbol).where(Symbol.snapshot_id == snapshot_id,
                                                 Symbol.qualified_name.like(f"%.{name}"))
                            .limit(limit)).all()
        if suffix:
            return list(suffix)
        return list(db.scalars(select(Symbol).where(Symbol.snapshot_id == snapshot_id,
                                                    func.lower(Symbol.name) == name.lower()).limit(limit)).all())


def symbol_evidence(scope: RetrievalScope, name: str, limit: int = 4) -> list[Evidence]:
    out: list[Evidence] = []
    for sym in find_symbols(scope.snapshot_id, name, limit=limit):
        if sym.symbol_type == "module":
            continue
        with session_scope() as db:
            chunks = db.scalars(select(Chunk).where(Chunk.snapshot_id == scope.snapshot_id,
                                                    Chunk.file_path == sym.file_path,
                                                    Chunk.start_line <= sym.end_line, Chunk.end_line >= sym.start_line)
                                .order_by(Chunk.start_line)).all()
            # prefer the chunk whose qualified name is the symbol itself
            exact = [c for c in chunks if c.qualified_symbol_name == sym.qualified_name]
            for c in (exact or chunks)[:3]:
                ev = chunk_to_evidence(c, "exact_symbol", query=name)
                ev.metadata["symbol_type"] = sym.symbol_type
                out.append(ev)
    return out


def read_file_range(scope: RetrievalScope, path: str, start: int, end: int) -> Evidence | None:
    start = max(1, int(start))
    end = max(start, min(int(end), start + MAX_RANGE_LINES - 1))
    with session_scope() as db:
        f = db.scalar(select(RepositoryFile).where(RepositoryFile.snapshot_id == scope.snapshot_id,
                                                   RepositoryFile.path == path))
        if f is None:
            return None
        content_hash, repo_id, lang, line_count = f.content_hash, f.repository_id, f.language, f.line_count
    if repo_id != scope.repository_id:
        return None
    raw = read_blob(repo_id, content_hash)
    if raw is None:
        return None
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    text, _ = redact_text(text)
    lines = text.split("\n")
    end = min(end, len(lines))
    if start > end:
        return None
    return Evidence(source_type="SOURCE_CODE", retrieval_method="file_range", content="\n".join(lines[start - 1:end]),
                    snapshot_id=scope.snapshot_id, file_path=path, start_line=start, end_line=end,
                    metadata={"chunk_kind": "file_range", "language": lang})


WHOLE_FILE_MAX_LINES = 600   # upper bound for "explain this file" questions
SEGMENT_MAX_CHARS = 2400     # every segment fits the smallest per-evidence prompt window (2,500 chars)


def read_file_segments(scope: RetrievalScope, path: str, max_lines: int = WHOLE_FILE_MAX_LINES,
                       max_chars: int = SEGMENT_MAX_CHARS) -> list[Evidence]:
    """Read a whole file (up to max_lines) as consecutive line-range segments, each small enough to be shown in full
    to every grader. Line numbers are preserved, so citations still point at exact ranges. A file longer than
    max_lines is reported as truncated in the last segment's metadata."""
    with session_scope() as db:
        f = db.scalar(select(RepositoryFile).where(RepositoryFile.snapshot_id == scope.snapshot_id,
                                                   RepositoryFile.path == path))
        if f is None:
            return []
        content_hash, repo_id, lang = f.content_hash, f.repository_id, f.language
    if repo_id != scope.repository_id:
        return []
    raw = read_blob(repo_id, content_hash)
    if raw is None:
        return []
    text, _ = redact_text(raw.decode("utf-8", errors="replace").replace("\r\n", "\n"))
    lines = text.split("\n")
    total = len(lines)
    lines = lines[:max_lines]
    out: list[Evidence] = []
    start, buf, size = 1, [], 0
    for i, line in enumerate(lines, 1):
        if buf and size + len(line) + 1 > max_chars:
            out.append((start, i - 1, buf))
            start, buf, size = i, [], 0
        buf.append(line)
        size += len(line) + 1
    if buf:
        out.append((start, start + len(buf) - 1, buf))
    segs = []
    for n, (a, b, body) in enumerate(out, 1):
        segs.append(Evidence(source_type="SOURCE_CODE", retrieval_method="whole_file", content="\n".join(body),
                             snapshot_id=scope.snapshot_id, file_path=path, start_line=a, end_line=b,
                             metadata={"chunk_kind": "file_range", "language": lang, "segment": n, "segments": len(out),
                                       "file_lines": total, "truncated": total > max_lines and n == len(out)}))
    return segs
