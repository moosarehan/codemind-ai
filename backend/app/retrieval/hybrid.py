"""Qdrant hybrid retrieval: dense (NVIDIA) + sparse (BM25) legs fused with Reciprocal Rank Fusion.

Isolation is enforced twice: mandatory workspace/repository/snapshot (+ source-type) filters are
applied *inside* each prefetch leg, and returned candidates are re-validated against the
authorized scope in SQLite before use. RRF scores are rank-fusion scores, not calibrated
relevance probabilities.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from qdrant_client import models
from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import Chunk, RetrievalLog
from app.database.session import session_scope
from app.embeddings import sparse
from app.embeddings.dense import DenseEmbedder
from app.integrations.model_provider import UsageTracker
from app.retrieval.evidence import Evidence, chunk_to_evidence
from app.retrieval.reranker import rerank
from app.vectorstore.qdrant_client import DENSE, SPARSE, get_qdrant


@dataclass
class RetrievalScope:
    workspace_id: str
    repository_id: str
    snapshot_id: str
    collection: str


def scope_filter(scope: RetrievalScope, source_types: list[str] | None = None, languages: list[str] | None = None,
                 path_prefix: str | None = None) -> models.Filter:
    must: list = [
        models.FieldCondition(key="workspace_id", match=models.MatchValue(value=scope.workspace_id)),
        models.FieldCondition(key="repository_id", match=models.MatchValue(value=scope.repository_id)),
        models.FieldCondition(key="snapshot_id", match=models.MatchValue(value=scope.snapshot_id)),
    ]
    if source_types:
        must.append(models.FieldCondition(key="source_type", match=models.MatchAny(any=list(source_types))))
    if languages:
        must.append(models.FieldCondition(key="language", match=models.MatchAny(any=list(languages))))
    # path_prefix is applied as a post-filter (relative_file_path is a keyword index, not full-text)
    return models.Filter(must=must)


def _validate_and_load(scope: RetrievalScope, ids: list[str]) -> dict[str, Chunk]:
    if not ids:
        return {}
    with session_scope() as db:
        rows = db.scalars(select(Chunk).where(Chunk.id.in_(ids), Chunk.snapshot_id == scope.snapshot_id,
                                              Chunk.repository_id == scope.repository_id,
                                              Chunk.workspace_id == scope.workspace_id)).all()
        return {r.id: r for r in rows}


async def search(query: str, scope: RetrievalScope, *, source_types: list[str] | None = None,
                 languages: list[str] | None = None, path_prefix: str | None = None, mode: str = "hybrid",
                 top_k: int | None = None, tracker: UsageTracker | None = None, run_id: str | None = None,
                 conversation_id: str | None = None, use_reranker: bool = True) -> list[Evidence]:
    s = get_settings()
    top_k = top_k or s.final_top_k
    t0 = time.perf_counter()
    flt = scope_filter(scope, source_types, languages, path_prefix)
    client = get_qdrant()
    fused_limit = max(top_k * 3, 30)
    if mode in ("hybrid", "dense"):
        qvec = await DenseEmbedder().embed_query(query, tracker=tracker)
    if mode in ("hybrid", "sparse"):
        svec = sparse.encode_query(query)
    if mode == "hybrid":
        res = client.query_points(
            collection_name=scope.collection,
            prefetch=[
                models.Prefetch(query=qvec, using=DENSE, filter=flt, limit=s.dense_top_k),
                models.Prefetch(query=svec, using=SPARSE, filter=flt, limit=s.sparse_top_k),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            query_filter=flt,
            limit=fused_limit, with_payload=["chunk_id", "snapshot_id", "repository_id", "workspace_id"],
        )
    elif mode == "dense":
        res = client.query_points(collection_name=scope.collection, query=qvec, using=DENSE, query_filter=flt,
                                  limit=fused_limit, with_payload=["chunk_id", "snapshot_id", "repository_id", "workspace_id"])
    elif mode == "sparse":
        res = client.query_points(collection_name=scope.collection, query=svec, using=SPARSE, query_filter=flt,
                                  limit=fused_limit, with_payload=["chunk_id", "snapshot_id", "repository_id", "workspace_id"])
    else:
        raise ValueError(f"unknown retrieval mode {mode}")
    ordered: list[tuple[str, float]] = []
    seen: set[str] = set()
    for p in res.points:
        pl = p.payload or {}
        cid = pl.get("chunk_id")
        # payload-level scope check (defence in depth; the filter already enforces this)
        if not cid or cid in seen or pl.get("snapshot_id") != scope.snapshot_id or pl.get("repository_id") != scope.repository_id \
                or pl.get("workspace_id") != scope.workspace_id:
            continue
        seen.add(cid)
        ordered.append((cid, float(p.score)))
    chunks = _validate_and_load(scope, [c for c, _ in ordered])
    candidates = [chunk_to_evidence(chunks[cid], mode, score, rank + 1, query)
                  for rank, (cid, score) in enumerate(ordered) if cid in chunks]
    if path_prefix:
        pref = path_prefix.strip("/").lower()
        filtered = [c for c in candidates if (c.file_path or "").lower().startswith(pref)]
        candidates = filtered or candidates  # a wrong prefix guess must not empty the result set
    candidates = _dedupe_overlaps(candidates)
    if use_reranker:
        candidates = rerank(query, candidates)
    out = candidates[:top_k]
    latency = (time.perf_counter() - t0) * 1000
    with session_scope() as db:
        db.add(RetrievalLog(run_id=run_id, conversation_id=conversation_id, repository_id=scope.repository_id,
                            snapshot_id=scope.snapshot_id, tool=f"qdrant_{mode}", query=query[:2000],
                            source_types=source_types, result_count=len(out), result_ids=[e.chunk_id for e in out],
                            latency_ms=latency))
    return out


def _dedupe_overlaps(items: list[Evidence]) -> list[Evidence]:
    """Drop lower-ranked chunks whose line range is contained in a higher-ranked chunk of the same file."""
    kept: list[Evidence] = []
    for ev in items:
        dup = False
        if ev.file_path and ev.start_line and ev.source_type not in ("GIT_HISTORY",):
            for k in kept:
                if k.file_path == ev.file_path and k.start_line and k.start_line <= ev.start_line and (k.end_line or 0) >= (ev.end_line or 0):
                    dup = True
                    break
        if not dup:
            kept.append(ev)
    return kept


def expand_context(scope: RetrievalScope, ev: Evidence, neighbors: int = 1) -> list[Evidence]:
    """Parent-context and neighbouring-chunk expansion for a code chunk."""
    out: list[Evidence] = []
    if not ev.chunk_id:
        return out
    with session_scope() as db:
        ch = db.get(Chunk, ev.chunk_id)
        if ch is None or ch.snapshot_id != scope.snapshot_id:
            return out
        if ch.parent_chunk_id:
            parent = db.get(Chunk, ch.parent_chunk_id)
            if parent is not None and parent.snapshot_id == scope.snapshot_id:
                out.append(chunk_to_evidence(parent, "parent_expansion"))
        if neighbors and ch.file_path and ch.start_line:
            sibs = db.scalars(select(Chunk).where(Chunk.snapshot_id == scope.snapshot_id, Chunk.file_path == ch.file_path,
                                                  Chunk.source_type == ch.source_type).order_by(Chunk.start_line)).all()
            idx = next((i for i, c in enumerate(sibs) if c.id == ch.id), None)
            if idx is not None:
                for j in range(max(0, idx - neighbors), min(len(sibs), idx + neighbors + 1)):
                    if j != idx:
                        out.append(chunk_to_evidence(sibs[j], "neighbor_expansion"))
    return out
