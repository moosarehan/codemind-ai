"""Snapshot indexing pipeline.

SQLite and Qdrant do not share a transaction, so indexing is staged and idempotent:
1. A snapshot row is created in PENDING/INDEXING state; nothing reads it until it is READY.
2. Files are scanned; unchanged files (same path + content hash as the active snapshot, same
   embedding/chunker configuration) reuse their chunks, analyses and cached embeddings;
   added/modified files are loaded, parsed and chunked again; deleted files are dropped.
3. Git history (incremental since the previous snapshot's commit) and issues are loaded.
4. The symbol table and dependency edges are rebuilt from all file analyses.
5. Dense (NVIDIA, cached) + sparse (local BM25) vectors are written to Qdrant with
   deterministic point ids. No SQLite write transaction is held during network calls.
6. Verification: SQLite chunk count must equal the Qdrant point count for the snapshot.
7. Publication: the snapshot becomes READY and the repository's active snapshot switches in one
   short SQLite transaction. On failure the partial snapshot is cleaned from both stores.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import delete, func, select, update

from app.chunking.ast_chunker import AstChunker
from app.chunking.configuration_chunker import configuration_chunks
from app.chunking.document_chunker import docling_chunks_to_drafts, markdown_chunks, text_chunks
from app.chunking.fallback_chunker import fallback_chunks
from app.chunking.git_chunker import commit_metadata_chunk, diff_chunks, issue_chunk
from app.chunking.parent_child import link_parent_ids
from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.models import (
    Chunk,
    Commit,
    CommitFileChange,
    DependencyEdge,
    Document,
    Issue,
    PullRequest,
    Repository,
    RepositoryFile,
    RepositorySnapshot,
    Symbol,
    utcnow,
)
from app.database.session import session_scope
from app.embeddings import sparse
from app.embeddings.dense import DenseEmbedder
from app.integrations.model_provider import ProviderError
from app.ingestion import classifier as C
from app.ingestion.git_importer import has_git_history, head_sha
from app.ingestion.scanner import RepositoryScanner
from app.ingestion.storage import source_dir, store_blob
from app.intelligence.call_graph import build_graph
from app.loaders.base import (
    CHUNKER_VERSION,
    ChunkDraft,
    LoadContext,
    deterministic_chunk_id,
    estimate_tokens,
    point_id_for,
    sha256_text,
)
from app.loaders.configuration import ConfigurationLoader
from app.loaders.git_history import load_git_history
from app.loaders.issues import GitHubIssueLoader, load_local_issue_export
from app.loaders.markdown import MarkdownLoader
from app.loaders.office import OfficeDocumentLoader
from app.loaders.pdf import PDFLoader
from app.loaders.source_code import SourceCodeLoader
from app.vectorstore.indexing import count_snapshot_points, delete_snapshot_points, upsert_points
from app.vectorstore.qdrant_client import collection_name, ensure_collection

log = get_logger(__name__)


class JobCancelled(Exception):
    pass


class IndexingBlocked(Exception):
    """Non-retryable condition (e.g. no consent for external processing)."""


ProgressFn = Callable[[str, float, str], None]


@dataclass
class IndexStats:
    files: int = 0
    reused_files: int = 0
    parsed_files: int = 0
    failed_files: int = 0
    added: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)
    chunks: int = 0
    embedding_cache_hits: int = 0
    embedded: int = 0
    symbols: int = 0
    edges: int = 0
    commits_new: int = 0
    issues: int = 0
    skipped: dict = field(default_factory=dict)
    parse_status: dict = field(default_factory=dict)
    secrets_redacted: int = 0
    timings: dict = field(default_factory=dict)
    embedding_rejected: list = field(default_factory=list)  # chunks the provider refused (content screening)

    def as_dict(self) -> dict:
        return {
            "files": self.files, "reused_files": self.reused_files, "parsed_files": self.parsed_files,
            "failed_files": self.failed_files, "added": self.added[:200], "modified": self.modified[:200],
            "deleted": self.deleted[:200], "renamed": [list(r) for r in self.renamed[:200]],
            "counts": {"added": len(self.added), "modified": len(self.modified), "deleted": len(self.deleted),
                       "renamed": len(self.renamed)},
            "chunks": self.chunks, "embedding_cache_hits": self.embedding_cache_hits, "embedded": self.embedded,
            "symbols": self.symbols, "edges": self.edges, "commits_new": self.commits_new, "issues": self.issues,
            "skipped": self.skipped, "parse_status": self.parse_status, "secrets_redacted": self.secrets_redacted,
            "timings_seconds": {k: round(v, 2) for k, v in self.timings.items()},
            "embedding_rejected": self.embedding_rejected[:200],
        }


_LOADERS = {
    "code": SourceCodeLoader(), "markdown": MarkdownLoader(), "pdf": PDFLoader(), "docx": OfficeDocumentLoader(),
    "config": ConfigurationLoader(),
}


def _loader_for(category: str, language: str | None, path: str):
    ext = path.lower().rsplit(".", 1)[-1] if "." in path else ""
    if ext == "pdf":
        return _LOADERS["pdf"]
    if ext == "docx":
        return _LOADERS["docx"]
    if category in (C.SOURCE_CODE, C.TEST, C.MIGRATION) or (category == C.DATABASE_SCHEMA and language not in ("sql", "prisma")):
        return _LOADERS["code"]
    if category == C.DOCUMENTATION:
        return _LOADERS["markdown"]
    return _LOADERS["config"]


def chunk_loaded(doc, category: str) -> tuple[list[ChunkDraft], str | None, str | None]:
    """Dispatch a LoadedDocument to the right chunking strategy. Returns (drafts, parse_status, error)."""
    meta = doc.metadata or {}
    lang = doc.language
    path = doc.file_path
    if meta.get("docling_chunks") is not None:
        return docling_chunks_to_drafts(meta["docling_chunks"], path, category, lang), "DOCLING", None
    if category in (C.SOURCE_CODE, C.TEST, C.MIGRATION) or (category == C.DATABASE_SCHEMA and lang not in ("sql", "prisma")):
        if lang == "sql":
            return configuration_chunks(doc.content, path, "sql", category), "PARSED", None
        res = AstChunker().chunk(doc.content, path, lang or "text", category)
        return res.chunks, res.parse_status, res.parse_error or meta.get("parse_error")
    if category == C.DOCUMENTATION:
        if lang == "markdown":
            return markdown_chunks(doc.content, path, category), "MARKDOWN", None
        return text_chunks(doc.content, path, category, lang), "TEXT", None
    if category in (C.CONFIGURATION, C.API_SPECIFICATION, C.DATABASE_SCHEMA):
        drafts = configuration_chunks(doc.content, path, lang, category)
        return drafts, meta.get("parse_status") or "PARSED", meta.get("parse_error")
    return fallback_chunks(doc.content, path, lang, category, "unknown_category"), "FALLBACK", None


class SnapshotIndexer:
    def __init__(self, repository_id: str, snapshot_id: str, progress: ProgressFn, check_cancel: Callable[[], None]):
        self.repository_id = repository_id
        self.snapshot_id = snapshot_id
        self.progress = progress
        self.check_cancel = check_cancel
        self.s = get_settings()
        self.stats = IndexStats()

    # ------------------------------------------------------------------ entry
    def run(self) -> dict:
        t_all = time.perf_counter()
        with session_scope() as db:
            repo = db.get(Repository, self.repository_id)
            snap = db.get(RepositorySnapshot, self.snapshot_id)
            if repo is None or snap is None:
                raise IndexingBlocked("Repository or snapshot no longer exists")
            if not repo.external_processing_consent:
                raise IndexingBlocked("Indexing blocked: the repository owner has not authorized sending repository "
                                      "content to the configured NVIDIA model service.")
            self.workspace_id = repo.workspace_id
            self.repo_kind = repo.source_kind
            self.web_base = f"https://github.com/{repo.github_owner}/{repo.github_repo}" if repo.github_owner else None
            self.import_options = repo.import_options or {}
            self.credential_id = repo.credential_id
            prev = db.get(RepositorySnapshot, repo.active_snapshot_id) if repo.active_snapshot_id else None
            self.prev_id = prev.id if prev and prev.status == "READY" and prev.id != snap.id else None
            self.prev_commit = prev.commit_sha if prev else None
            self.prev_compatible = bool(prev and prev.embedding_model == self.s.dense_embedding_model
                                        and prev.chunker_version == CHUNKER_VERSION)
            snap.status = "INDEXING"
            snap.parent_snapshot_id = self.prev_id
        self._cleanup_partial()  # idempotent restart: remove anything a previous attempt left behind
        root = source_dir(self.repository_id)
        if not root.is_dir():
            raise IndexingBlocked("Repository source directory is missing")
        commit_sha = head_sha(root) if has_git_history(root) else None

        dims = asyncio.run(DenseEmbedder().dimensions())
        coll = collection_name(self.s.dense_embedding_model, dims)
        ensure_collection(coll, dims)
        with session_scope() as db:
            snap = db.get(RepositorySnapshot, self.snapshot_id)
            snap.commit_sha = commit_sha
            snap.embedding_model = self.s.dense_embedding_model
            snap.embedding_dimensions = dims
            snap.sparse_model = self.s.sparse_embedding_model
            snap.collection_name = coll
            snap.chunker_version = CHUNKER_VERSION
        self.collection = coll
        self.commit_sha = commit_sha
        ctx = LoadContext(self.workspace_id, self.repository_id, self.snapshot_id, commit_sha,
                          f"{self.web_base}/blob/{commit_sha}" if (self.web_base and commit_sha) else None)

        t = time.perf_counter()
        self.progress("scanning", 3, "Scanning repository files")
        scan = RepositoryScanner(root, include_lockfiles=bool(self.import_options.get("include_lockfiles")),
                                 extra_excludes=self.import_options.get("exclude_patterns") or []).scan()
        self.stats.skipped = scan.skipped
        self.stats.files = len(scan.files)
        self.stats.timings["scan"] = time.perf_counter() - t
        if not scan.files:
            raise IndexingBlocked("No supported files were found in the repository")

        t = time.perf_counter()
        drafts_by_file, analyses = self._process_files(scan.files, ctx, root)
        self.stats.timings["load_and_chunk"] = time.perf_counter() - t

        t = time.perf_counter()
        git_drafts, history = self._git_and_issues(root)
        self.stats.timings["git_and_issues"] = time.perf_counter() - t

        t = time.perf_counter()
        self.progress("dependencies", 45, "Building symbol index and dependency graph")
        test_paths = {f.path for f in scan.files if f.category == C.TEST}
        symbols, edges = build_graph(self.snapshot_id, analyses, test_paths)
        self._store_graph(symbols, edges)
        self.stats.timings["dependency_graph"] = time.perf_counter() - t

        t = time.perf_counter()
        qname_to_sid = {}
        for s in symbols:
            qname_to_sid.setdefault(s["qualified_name"], s["id"])
        chunk_rows = self._persist_chunks(drafts_by_file, git_drafts, qname_to_sid, ctx)
        self.stats.chunks = len(chunk_rows)
        self.stats.timings["persist_chunks"] = time.perf_counter() - t

        t = time.perf_counter()
        self._embed_and_upsert(chunk_rows)
        self.stats.timings["embed_and_index"] = time.perf_counter() - t

        self.progress("verifying", 96, "Verifying SQLite and Qdrant consistency")
        with session_scope() as db:
            n_sql = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.snapshot_id == self.snapshot_id))
        n_q = count_snapshot_points(self.collection, self.snapshot_id)
        if n_sql != n_q:
            raise RuntimeError(f"Verification failed: {n_sql} chunks in SQLite but {n_q} points in Qdrant")

        self.stats.timings["total"] = time.perf_counter() - t_all
        self._publish(history, len(scan.files), len(symbols))
        self.progress("published", 100, f"Snapshot published: {n_sql} chunks, {len(symbols)} symbols")
        return self.stats.as_dict()

    # ------------------------------------------------------------------ files
    def _previous_files(self) -> dict[str, RepositoryFile]:
        if not (self.prev_id and self.prev_compatible):
            return {}
        with session_scope() as db:
            return {f.path: f for f in db.scalars(select(RepositoryFile).where(RepositoryFile.snapshot_id == self.prev_id))}

    def _process_files(self, files, ctx: LoadContext, root: Path):
        prev = self._previous_files()
        prev_by_hash: dict[str, str] = {}
        for p, f in prev.items():
            prev_by_hash.setdefault(f.content_hash, p)
        current_paths = {f.path for f in files}
        if self.prev_id:
            with session_scope() as db:
                all_prev = {f.path: f.content_hash for f in db.scalars(
                    select(RepositoryFile).where(RepositoryFile.snapshot_id == self.prev_id))}
            deleted = [p for p in all_prev if p not in current_paths]
            for f in files:
                if f.path not in all_prev:
                    old = next((p for p in deleted if all_prev[p] == f.content_hash), None)
                    if old:
                        self.stats.renamed.append((old, f.path))
                    else:
                        self.stats.added.append(f.path)
                elif all_prev[f.path] != f.content_hash:
                    self.stats.modified.append(f.path)
            renamed_old = {o for o, _ in self.stats.renamed}
            self.stats.deleted = [p for p in deleted if p not in renamed_old]
        drafts_by_file: dict[str, tuple[str, list[ChunkDraft], dict]] = {}
        analyses: dict[str, dict] = {}
        total = len(files)
        # Batch all changed PDF/DOCX files into one isolated Docling child process.
        binary_docs = [f.abs_path for f in files if f.path.lower().endswith((".pdf", ".docx"))
                       and not (prev.get(f.path) is not None and prev[f.path].content_hash == f.content_hash)]
        if binary_docs:
            from app.loaders import pdf as pdf_loader

            self.progress("parsing", 5, f"Converting {len(binary_docs)} PDF/DOCX document(s) with Docling")
            pdf_loader.PREFETCHED.update(pdf_loader.convert_many(binary_docs))
            self.check_cancel()
        for i, f in enumerate(files):
            if i % 20 == 0:
                self.check_cancel()
                self.progress("parsing", 5 + 35 * i / max(1, total), f"Parsing files ({i}/{total})")
            store_blob(self.repository_id, f.content_hash, f.abs_path)
            pf = prev.get(f.path)
            file_id = None
            if pf is not None and pf.content_hash == f.content_hash:
                # Unchanged: reuse previous chunks + analysis (no reparse).
                file_id = self._copy_file(pf)
                drafts_by_file[f.path] = (file_id, [], {"reused_from": pf.id})
                if pf.analysis:
                    analyses[f.path] = pf.analysis
                self.stats.reused_files += 1
                self.stats.parse_status[pf.parse_status or "UNKNOWN"] = self.stats.parse_status.get(pf.parse_status or "UNKNOWN", 0) + 1
                continue
            loader = _loader_for(f.category, f.language, f.path)
            parse_status, parse_error, analysis, drafts, redacted = None, None, None, [], 0
            try:
                docs = loader.load(f.abs_path, f.path, f.language, f.category, ctx)
                for doc in docs:
                    d, st, err = chunk_loaded(doc, f.category)
                    drafts.extend(d)
                    parse_status, parse_error = st, err
                    analysis = (doc.metadata or {}).get("analysis") or analysis
                    redacted += int((doc.metadata or {}).get("secrets_redacted") or 0)
                    if doc.metadata.get("parse_status") in ("AST_PARTIAL", "PARSE_ERROR") and parse_status == "AST_OK":
                        parse_status = doc.metadata["parse_status"]
                line_count = docs[0].content.count("\n") + 1 if docs else 0
                status = "INDEXED"
                self.stats.parsed_files += 1
            except Exception as exc:  # loader failure must not abort the snapshot
                log.warning("Failed to load %s: %s", f.path, exc)
                parse_status, parse_error, line_count, status = "LOAD_FAILED", f"{type(exc).__name__}: {str(exc)[:300]}", 0, "FAILED"
                self.stats.failed_files += 1
            self.stats.secrets_redacted += redacted
            self.stats.parse_status[parse_status or "UNKNOWN"] = self.stats.parse_status.get(parse_status or "UNKNOWN", 0) + 1
            if analysis:
                analyses[f.path] = analysis
            with session_scope() as db:
                rf = RepositoryFile(repository_id=self.repository_id, snapshot_id=self.snapshot_id, path=f.path,
                                    language=f.language, category=f.category, content_hash=f.content_hash,
                                    size_bytes=f.size, line_count=line_count, commit_sha=self.commit_sha,
                                    indexing_status=status, parse_status=parse_status, parse_error=parse_error,
                                    secrets_redacted=redacted, analysis=analysis, last_indexed_at=utcnow())
                db.add(rf)
                db.flush()
                file_id = rf.id
            drafts_by_file[f.path] = (file_id, drafts, {})
        return drafts_by_file, analyses

    def _copy_file(self, pf: RepositoryFile) -> str:
        with session_scope() as db:
            rf = RepositoryFile(repository_id=self.repository_id, snapshot_id=self.snapshot_id, path=pf.path,
                                language=pf.language, category=pf.category, content_hash=pf.content_hash,
                                size_bytes=pf.size_bytes, line_count=pf.line_count, commit_sha=self.commit_sha,
                                indexing_status=pf.indexing_status, parse_status=pf.parse_status, parse_error=pf.parse_error,
                                secrets_redacted=pf.secrets_redacted, analysis=pf.analysis, last_indexed_at=utcnow())
            db.add(rf)
            db.flush()
            return rf.id

    # ------------------------------------------------------------------ git / issues
    def _git_and_issues(self, root: Path) -> tuple[list[ChunkDraft], dict]:
        self.progress("git_history", 41, "Reading Git history")
        since = self.prev_commit if (self.prev_id and self.prev_commit) else None
        history = load_git_history(root, self.s.max_git_commits, since_sha=since)
        drafts: list[ChunkDraft] = []
        with session_scope() as db:
            known = set(db.scalars(select(Commit.sha).where(Commit.repository_id == self.repository_id)))
        new_commits = [c for c in history["commits"] if c["sha"] not in known]
        with session_scope() as db:
            for c in new_commits:
                row = Commit(repository_id=self.repository_id, sha=c["sha"], parents=c["parents"],
                             author_name=c["author_name"], author_email=c["author_email"],
                             authored_at=_dt(c["authored_at"]), committed_at=_dt(c["committed_at"]), message=c["message"],
                             insertions=c.get("insertions", 0), deletions=c.get("deletions", 0), issue_refs=c["issue_refs"])
                db.add(row)
                db.flush()
                for f in c["files"]:
                    db.add(CommitFileChange(commit_id=row.id, path=f["path"], old_path=f.get("old_path"),
                                            change_type=f["change_type"], additions=f["additions"], deletions=f["deletions"],
                                            diff=f.get("diff")))
        self.stats.commits_new = len(new_commits)
        # Commit + diff chunks for every commit in the repository (bounded), rebuilt per snapshot.
        with session_scope() as db:
            commits = db.scalars(select(Commit).where(Commit.repository_id == self.repository_id)
                                 .order_by(Commit.committed_at.desc()).limit(self.s.max_git_commits)).all()
            for c in commits:
                cd = {"sha": c.sha, "parents": c.parents or [], "author_name": c.author_name,
                      "committed_at": c.committed_at.isoformat() if c.committed_at else None, "message": c.message,
                      "issue_refs": c.issue_refs or [],
                      "files": [{"path": f.path, "old_path": f.old_path, "change_type": f.change_type,
                                 "additions": f.additions, "deletions": f.deletions, "diff": f.diff} for f in c.changes]}
                drafts.append(commit_metadata_chunk(cd, self.web_base))
                drafts.extend(diff_chunks(cd, self.web_base))
        # Issues / PRs
        issues_data = {"issues": [], "pull_requests": []}
        local = load_local_issue_export(root)
        issues_data["issues"] += local["issues"]
        issues_data["pull_requests"] += local["pull_requests"]
        if self.repo_kind in ("GITHUB_PUBLIC", "GITHUB_PRIVATE") and self.import_options.get("import_github_issues", True):
            try:
                token = _credential_token(self.credential_id)
                with session_scope() as db:
                    repo = db.get(Repository, self.repository_id)
                    owner, name = repo.github_owner, repo.github_repo
                gh = GitHubIssueLoader(owner, name, token).load(max_items=int(self.import_options.get("max_issues", 100)))
                issues_data["issues"] += gh["issues"]
                issues_data["pull_requests"] += gh["pull_requests"]
                for note in gh.get("notes") or []:
                    history.setdefault("warnings", []).append(note)
                    self.progress("issues", 44, f"Warning: {note}")
            except Exception as exc:
                log.warning("GitHub issue import skipped: %s", exc)
                history.setdefault("warnings", []).append(f"GitHub issues not imported: {exc}")
                self.progress("issues", 44, f"Warning: GitHub issues not imported: {exc}")
        jira_key = self.import_options.get("jira_project_key")
        if jira_key:
            try:
                from app.integrations.jira import JiraIssueLoader

                if self.s.jira_base_url and self.s.jira_email and self.s.jira_api_token:
                    issues_data["issues"] += JiraIssueLoader(self.s.jira_base_url, self.s.jira_email,
                                                             self.s.jira_api_token).load(jira_key)
            except Exception as exc:
                history.setdefault("warnings", []).append(f"Jira issues not imported: {exc}")
        with session_scope() as db:
            for it in issues_data["issues"]:
                ext = str(it["external_id"])
                row = db.scalar(select(Issue).where(Issue.repository_id == self.repository_id, Issue.provider == it["provider"],
                                                    Issue.external_id == ext))
                if row is None:
                    row = Issue(repository_id=self.repository_id, provider=it["provider"], external_id=ext, title=it["title"])
                    db.add(row)
                row.title, row.body, row.state = it["title"], it.get("body"), it.get("state")
                row.labels, row.url, row.comments = it.get("labels"), it.get("url"), it.get("comments")
                row.linked_commits = it.get("linked_commits") or _commits_referencing(db, self.repository_id, ext)
                row.created_at_ext, row.updated_at_ext = it.get("created_at"), it.get("updated_at")
                it["linked_commits"] = row.linked_commits
                drafts.append(issue_chunk(it, "ISSUE"))
            for it in issues_data["pull_requests"]:
                row = db.scalar(select(PullRequest).where(PullRequest.repository_id == self.repository_id,
                                                          PullRequest.provider == it["provider"],
                                                          PullRequest.number == int(it["number"])))
                if row is None:
                    row = PullRequest(repository_id=self.repository_id, provider=it["provider"], number=int(it["number"]),
                                      title=it["title"])
                    db.add(row)
                row.title, row.body, row.state, row.url = it["title"], it.get("body"), it.get("state"), it.get("url")
                row.merged_at, row.commits, row.review_comments = it.get("merged_at"), it.get("commits"), it.get("review_comments")
                drafts.append(issue_chunk(it, "PULL_REQUEST"))
        self.stats.issues = len(issues_data["issues"]) + len(issues_data["pull_requests"])
        return drafts, history

    # ------------------------------------------------------------------ graph
    def _store_graph(self, symbols: list[dict], edges) -> None:
        with session_scope() as db:
            for i in range(0, len(symbols), 1000):
                db.bulk_insert_mappings(Symbol, [{
                    "id": s["id"], "repository_id": self.repository_id, "snapshot_id": self.snapshot_id,
                    "file_path": s["file_path"], "language": s.get("language"), "name": s["name"][:300],
                    "qualified_name": s["qualified_name"][:600], "symbol_type": s["symbol_type"], "start_line": s["start_line"],
                    "end_line": s["end_line"], "signature": s.get("signature"), "parent_symbol_id": s.get("parent_symbol_id"),
                    "docstring": s.get("docstring"), "is_test": bool(s.get("is_test")), "meta": s.get("meta") or {},
                } for s in symbols[i:i + 1000]])
            for i in range(0, len(edges), 2000):
                db.bulk_insert_mappings(DependencyEdge, [{
                    "repository_id": self.repository_id, "snapshot_id": self.snapshot_id, "source_symbol_id": e.source,
                    "target_symbol_id": e.target, "target_name": e.target_name[:600], "relationship_type": e.rel,
                    "evidence_file": e.file, "evidence_line": e.line, "resolution_status": e.status, "confidence": e.confidence,
                } for e in edges[i:i + 2000]])
        self.stats.symbols, self.stats.edges = len(symbols), len(edges)

    # ------------------------------------------------------------------ chunks
    def _persist_chunks(self, drafts_by_file, git_drafts, qname_to_sid, ctx: LoadContext) -> list[Chunk]:
        self.progress("chunks", 50, "Storing chunks")
        rows: list[Chunk] = []
        # 1) reused files: copy previous chunks with new deterministic ids
        reused = {fid: meta["reused_from"] for path, (fid, drafts, meta) in drafts_by_file.items() if meta.get("reused_from")}
        if reused:
            with session_scope() as db:
                prev_file_paths = {pf_id: path for path, (fid, _, meta) in drafts_by_file.items()
                                   if (pf_id := meta.get("reused_from"))}
                fid_by_path = {path: fid for path, (fid, _, _) in drafts_by_file.items()}
                old_chunks = db.scalars(select(Chunk).where(Chunk.snapshot_id == self.prev_id,
                                                            Chunk.file_path.in_(list(prev_file_paths.values())))).all()
                old_sym_q = dict(db.execute(select(Symbol.id, Symbol.qualified_name)
                                            .where(Symbol.snapshot_id == self.prev_id)).all())
                id_map: dict[str, str] = {}
                for oc in old_chunks:
                    nid = deterministic_chunk_id(self.snapshot_id, oc.file_path, oc.qualified_symbol_name, oc.start_line,
                                                 oc.end_line, oc.content_hash, oc.chunk_kind + str(oc.segment_index))
                    id_map[oc.id] = nid
                for oc in old_chunks:
                    nid = id_map[oc.id]
                    if oc.chunk_kind.endswith("_segment"):
                        sid = qname_to_sid.get(oc.qualified_symbol_name or "")
                    else:
                        sid = qname_to_sid.get(old_sym_q.get(oc.parent_symbol_id or "", ""))
                    rows.append(Chunk(
                        id=nid, point_id=point_id_for(nid), workspace_id=self.workspace_id, repository_id=self.repository_id,
                        snapshot_id=self.snapshot_id, document_id=None, file_id=fid_by_path.get(oc.file_path),
                        source_type=oc.source_type, chunk_kind=oc.chunk_kind, file_path=oc.file_path, language=oc.language,
                        content=oc.content, context_header=oc.context_header, start_line=oc.start_line, end_line=oc.end_line,
                        page_number=oc.page_number, commit_sha=self.commit_sha, symbol_name=oc.symbol_name,
                        qualified_symbol_name=oc.qualified_symbol_name,
                        parent_symbol_id=sid,
                        parent_chunk_id=id_map.get(oc.parent_chunk_id) if oc.parent_chunk_id else None,
                        segment_index=oc.segment_index, content_hash=oc.content_hash,
                        source_url=_rewrite_url(oc.source_url, ctx), fallback_parsed=oc.fallback_parsed, meta=oc.meta))
        # 2) newly parsed files
        for path, (fid, drafts, meta) in drafts_by_file.items():
            if meta.get("reused_from") or not drafts:
                continue
            doc_id = None
            with session_scope() as db:
                d = Document(workspace_id=self.workspace_id, repository_id=self.repository_id, snapshot_id=self.snapshot_id,
                             file_id=fid, source_type=drafts[0].source_type, file_path=path, language=drafts[0].language,
                             commit_sha=self.commit_sha, source_url=f"{ctx.source_url_base}/{path}" if ctx.source_url_base else None,
                             meta={"chunks": len(drafts)})
                db.add(d)
                db.flush()
                doc_id = d.id
            rows.extend(self._rows_from_drafts(drafts, fid, doc_id, qname_to_sid, ctx))
        # 3) git / issue drafts
        rows.extend(self._rows_from_drafts(git_drafts, None, None, qname_to_sid, ctx))
        # de-duplicate deterministic ids (identical content at identical location)
        unique: dict[str, Chunk] = {}
        for r in rows:
            unique.setdefault(r.id, r)
        rows = list(unique.values())
        with session_scope() as db:
            for i in range(0, len(rows), 500):
                db.add_all(rows[i:i + 500])
                db.flush()
        return rows

    def _rows_from_drafts(self, drafts: list[ChunkDraft], file_id, doc_id, qname_to_sid, ctx) -> list[Chunk]:
        ids = []
        for d in drafts:
            h = sha256_text(d.content)
            ids.append(deterministic_chunk_id(self.snapshot_id, d.file_path or d.qualified_symbol_name, d.qualified_symbol_name,
                                              d.start_line if d.start_line is not None else d.page_number,
                                              d.end_line, h, d.chunk_kind + str(d.segment_index)))
        parents = link_parent_ids(drafts, ids)
        out = []
        for d, cid, parent in zip(drafts, ids, parents):
            if d.chunk_kind.endswith("_segment"):
                psid = qname_to_sid.get(d.qualified_symbol_name or "")
            else:
                psid = qname_to_sid.get(d.parent_symbol_key or "")
            url = d.source_url
            if url is None and d.file_path and ctx.source_url_base and d.source_type not in ("GIT_HISTORY", "ISSUE", "PULL_REQUEST"):
                url = f"{ctx.source_url_base}/{d.file_path}" + (f"#L{d.start_line}-L{d.end_line}" if d.start_line else "")
            out.append(Chunk(
                id=cid, point_id=point_id_for(cid), workspace_id=self.workspace_id, repository_id=self.repository_id,
                snapshot_id=self.snapshot_id, document_id=doc_id, file_id=file_id, source_type=d.source_type,
                chunk_kind=d.chunk_kind, file_path=d.file_path, language=d.language, content=d.content,
                context_header=d.context_header, start_line=d.start_line, end_line=d.end_line, page_number=d.page_number,
                commit_sha=d.commit_sha or (self.commit_sha if d.source_type not in ("ISSUE", "PULL_REQUEST") else None),
                symbol_name=(d.symbol_name or None) and d.symbol_name[:300],
                qualified_symbol_name=(d.qualified_symbol_name or None) and d.qualified_symbol_name[:600],
                parent_symbol_id=psid, parent_chunk_id=parent, segment_index=d.segment_index, content_hash=sha256_text(d.content),
                source_url=url, fallback_parsed=d.fallback_parsed, meta=d.metadata))
        return out

    # ------------------------------------------------------------------ vectors
    def _embed_and_upsert(self, rows: list[Chunk]) -> None:
        embedder = DenseEmbedder()
        total = len(rows)
        # Larger parts mean fewer Qdrant round trips; the embedder still splits API calls to the NVIDIA batch limit.
        batch = max(64, self.s.nvidia_embedding_batch_size * 16)

        def texts_for(part: list[Chunk]) -> list[str]:
            texts = []
            for r in part:
                text = ((r.context_header or "").strip() + "\n\n" + r.content).strip() if r.context_header else r.content
                if estimate_tokens(text) > self.s.dense_embedding_max_input_tokens:
                    text = text[: self.s.dense_embedding_max_input_tokens * 3]  # hard bound: never exceed model input
                texts.append(text)
            return texts

        def index_part(part: list[Chunk], texts: list[str], dense) -> int:
            # CPU-bound BM25 encoding + Qdrant upsert, run in a worker thread so the next part can embed meanwhile.
            upsert_points(self.collection, part, dense, sparse.encode_documents(texts))
            return len(part)

        rejected: list[Chunk] = []

        async def embed_safe(part: list[Chunk], texts: list[str]) -> tuple[list[Chunk], list[str], list, int]:
            """Embed a part; if the provider refuses it under content screening (HTTP 422), bisect to find the exact
            refused chunk(s), exclude only those, and keep everything else. No substitute vectors are ever used."""
            try:
                dense, hits = await embedder.embed_passages(texts)
                return part, texts, dense, hits
            except ProviderError as exc:
                if getattr(exc, "status_code", None) != 422 or "safety" not in str(exc).lower():
                    raise
                if len(part) == 1:
                    rejected.append(part[0])
                    return [], [], [], 0
                mid = len(part) // 2
                a = await embed_safe(part[:mid], texts[:mid])
                b = await embed_safe(part[mid:], texts[mid:])
                return a[0] + b[0], a[1] + b[1], a[2] + b[2], a[3] + b[3]

        async def run():
            done = 0
            pending: asyncio.Task | None = None
            for i in range(0, total, batch):
                self.check_cancel()
                part, texts, dense, hits = await embed_safe(rows[i:i + batch], texts_for(rows[i:i + batch]))
                if not part:
                    continue
                self.stats.embedding_cache_hits += hits
                self.stats.embedded += len(texts) - hits
                if pending is not None:  # keep at most one upsert in flight (bounded memory, ordered progress)
                    done += await pending
                    self.progress("embedding", 52 + 43 * done / max(1, total),
                                  f"Embedding and indexing chunks ({done}/{total}, {self.stats.embedding_cache_hits} cached)")
                pending = asyncio.create_task(asyncio.to_thread(index_part, part, texts, dense))
            if pending is not None:
                done += await pending
                self.progress("embedding", 52 + 43 * done / max(1, total),
                              f"Embedding and indexing chunks ({done}/{total}, {self.stats.embedding_cache_hits} cached)")

        asyncio.run(run())
        if rejected:
            # Keep SQLite and Qdrant consistent: chunks without a vector are removed from this snapshot and reported.
            ids = [r.id for r in rejected]
            with session_scope() as db:
                db.execute(delete(Chunk).where(Chunk.id.in_(ids)))
                db.execute(update(Chunk).where(Chunk.parent_chunk_id.in_(ids)).values(parent_chunk_id=None))
            self.stats.embedding_rejected = [{"chunk_id": r.id, "file_path": r.file_path, "start_line": r.start_line,
                                              "end_line": r.end_line, "source_type": r.source_type} for r in rejected]
            self.stats.chunks -= len(rejected)
            log.warning("Provider content screening refused %d chunk(s); excluded from the index", len(rejected))
            self.progress("embedding", 95, f"Warning: the embedding provider's content screening refused {len(rejected)} "
                          f"chunk(s); they were excluded from search: "
                          + ", ".join(f"{r.file_path or r.source_type}:{r.start_line or ''}" for r in rejected[:5]))

    # ------------------------------------------------------------------ publish / cleanup
    def _publish(self, history: dict, file_count: int, symbol_count: int) -> None:
        with session_scope() as db:
            snap = db.get(RepositorySnapshot, self.snapshot_id)
            repo = db.get(Repository, self.repository_id)
            commit_count = db.scalar(select(func.count()).select_from(Commit).where(Commit.repository_id == self.repository_id))
            snap.status = "READY"
            snap.published_at = utcnow()
            snap.file_count = file_count
            snap.chunk_count = self.stats.chunks
            snap.symbol_count = symbol_count
            snap.commit_count = commit_count or 0
            snap.history_truncated = bool(history.get("truncated"))
            snap.stats = {**self.stats.as_dict(), "history_note": history.get("note"), "warnings": history.get("warnings", [])}
            repo.active_snapshot_id = snap.id
            repo.status = "READY"
            repo.git_history_available = bool(history.get("available")) or bool(commit_count)
            repo.git_history_note = history.get("note")

    def _cleanup_partial(self) -> None:
        cleanup_snapshot_data(self.snapshot_id, delete_row=False)


def cleanup_snapshot_data(snapshot_id: str, delete_row: bool = True) -> None:
    """Remove a snapshot's rows and points (used for failed/partial snapshots and retention)."""
    with session_scope() as db:
        snap = db.get(RepositorySnapshot, snapshot_id)
        coll = snap.collection_name if snap else None
    try:
        delete_snapshot_points(coll, snapshot_id)
    except Exception as exc:
        log.warning("Qdrant cleanup for snapshot %s failed: %s", snapshot_id, exc)
    with session_scope() as db:
        for model in (DependencyEdge, Symbol, Chunk, Document, RepositoryFile):
            db.execute(delete(model).where(model.snapshot_id == snapshot_id))
        if delete_row:
            db.execute(delete(RepositorySnapshot).where(RepositorySnapshot.id == snapshot_id))


def _dt(s: str | None):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _commits_referencing(db, repository_id: str, external_id: str) -> list[str]:
    if not external_id.startswith("#") and "-" not in external_id:
        return []
    rows = db.scalars(select(Commit).where(Commit.repository_id == repository_id)).all()
    return [c.sha for c in rows if external_id in (c.issue_refs or [])][:20]


def _rewrite_url(url: str | None, ctx: LoadContext) -> str | None:
    if not url or not ctx.source_url_base or "/blob/" not in url:
        return url
    base, _, rest = url.partition("/blob/")
    _, _, path = rest.partition("/")
    return f"{ctx.source_url_base}/{path}"


def _credential_token(credential_id: str | None) -> str | None:
    if not credential_id:
        return None
    from app.core.security import decrypt_secret
    from app.database.models import IntegrationCredential

    with session_scope() as db:
        cred = db.get(IntegrationCredential, credential_id)
        return decrypt_secret(cred.encrypted_token) if cred else None
