"""Qdrant point writes/deletes for snapshots (idempotent: deterministic point ids)."""
from __future__ import annotations

from qdrant_client import models

from app.vectorstore.qdrant_client import DENSE, SPARSE, get_qdrant


def payload_for(chunk) -> dict:
    return {
        "workspace_id": chunk.workspace_id, "repository_id": chunk.repository_id, "snapshot_id": chunk.snapshot_id,
        "chunk_id": chunk.id, "document_id": chunk.document_id, "source_type": chunk.source_type,
        "chunk_kind": chunk.chunk_kind, "relative_file_path": chunk.file_path, "language": chunk.language,
        "symbol_name": chunk.symbol_name, "qualified_symbol_name": chunk.qualified_symbol_name,
        "parent_symbol_id": chunk.parent_symbol_id, "start_line": chunk.start_line, "end_line": chunk.end_line,
        "page_number": chunk.page_number, "commit_sha": chunk.commit_sha, "content_hash": chunk.content_hash,
        "source_url": chunk.source_url,
        # The canonical text lives in SQLite (chunks.content); only a short preview is kept here.
        "preview": (chunk.content or "")[:300],
    }


def upsert_points(collection: str, chunks: list, dense: list[list[float]], sparse: list[models.SparseVector]) -> None:
    points = [
        models.PointStruct(id=c.point_id, vector={DENSE: d, SPARSE: s}, payload=payload_for(c))
        for c, d, s in zip(chunks, dense, sparse)
    ]
    for i in range(0, len(points), 128):
        get_qdrant().upsert(collection_name=collection, points=points[i:i + 128], wait=True)


def _filter(**kv) -> models.Filter:
    return models.Filter(must=[models.FieldCondition(key=k, match=models.MatchValue(value=v)) for k, v in kv.items()])


def delete_snapshot_points(collection: str | None, snapshot_id: str) -> None:
    if not collection:
        return
    client = get_qdrant()
    if client.collection_exists(collection):
        client.delete(collection_name=collection, points_selector=models.FilterSelector(filter=_filter(snapshot_id=snapshot_id)),
                      wait=True)


def delete_repository_points(collections: list[str], repository_id: str) -> None:
    client = get_qdrant()
    for col in set(c for c in collections if c):
        if client.collection_exists(col):
            client.delete(collection_name=col, points_selector=models.FilterSelector(filter=_filter(repository_id=repository_id)),
                          wait=True)


def count_snapshot_points(collection: str, snapshot_id: str) -> int:
    return get_qdrant().count(collection_name=collection, count_filter=_filter(snapshot_id=snapshot_id), exact=True).count
