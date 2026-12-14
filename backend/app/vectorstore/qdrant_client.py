"""Qdrant connection and collection management.

One collection per dense-embedding configuration (model + dimension), named
``{QDRANT_COLLECTION}_{fingerprint}``. Changing the embedding model therefore never mixes vector
spaces: snapshots record the collection they were indexed into, and a repository whose snapshot
uses another configuration must be re-indexed (a compatible rebuild) before chat.
Named vectors: "dense" (cosine, NVIDIA embeddings) and "sparse" (BM25 with IDF modifier).
"""
from __future__ import annotations

import hashlib
import threading

from qdrant_client import QdrantClient, models

from app.core.config import get_settings

DENSE = "dense"
SPARSE = "sparse"
PAYLOAD_INDEXES = {
    "workspace_id": models.PayloadSchemaType.KEYWORD,
    "repository_id": models.PayloadSchemaType.KEYWORD,
    "snapshot_id": models.PayloadSchemaType.KEYWORD,
    "source_type": models.PayloadSchemaType.KEYWORD,
    "chunk_id": models.PayloadSchemaType.KEYWORD,
    "relative_file_path": models.PayloadSchemaType.KEYWORD,
    "language": models.PayloadSchemaType.KEYWORD,
    "symbol_name": models.PayloadSchemaType.KEYWORD,
    "commit_sha": models.PayloadSchemaType.KEYWORD,
}

_client: QdrantClient | None = None
_lock = threading.Lock()
_ensured: set[str] = set()


def get_qdrant() -> QdrantClient:
    global _client
    with _lock:
        if _client is None:
            s = get_settings()
            _client = QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key, timeout=s.qdrant_timeout_seconds, prefer_grpc=False)
        return _client


def collection_name(model: str, dims: int) -> str:
    fp = hashlib.sha256(f"{model}|{dims}|bm25-idf".encode()).hexdigest()[:10]
    return f"{get_settings().qdrant_collection}_{fp}"


def ensure_collection(name: str, dims: int) -> None:
    if name in _ensured:
        return
    client = get_qdrant()
    if not client.collection_exists(name):
        client.create_collection(
            collection_name=name,
            vectors_config={DENSE: models.VectorParams(size=dims, distance=models.Distance.COSINE, on_disk=True)},
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF,
                                                                     index=models.SparseIndexParams(on_disk=True))},
            on_disk_payload=True,
        )
    else:
        info = client.get_collection(name)
        vec = info.config.params.vectors
        size = vec[DENSE].size if isinstance(vec, dict) else None
        if size != dims:
            raise RuntimeError(f"Qdrant collection {name} has dimension {size}, expected {dims}")
    for field, schema in PAYLOAD_INDEXES.items():
        try:
            client.create_payload_index(name, field_name=field, field_schema=schema, wait=True)
        except Exception:  # index already exists
            pass
    _ensured.add(name)


def qdrant_healthy() -> tuple[bool, str]:
    try:
        get_qdrant().get_collections()
        return True, "ok"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:200]}"
