"""NVIDIA dense embeddings with a SQLite cache keyed by content hash + model + dimensions + input type.

Passages use input_type="passage" and queries input_type="query" with the same model. Oversized
inputs are never truncated: callers must split them first (an error is raised instead).
"""
from __future__ import annotations

import hashlib
from array import array

from sqlalchemy import select

from app.core.config import get_settings
from app.database.models import EmbeddingCache
from app.database.session import session_scope
from app.integrations.model_provider import NvidiaProvider, UsageTracker, get_provider
from app.loaders.base import estimate_tokens


class EmbeddingInputTooLarge(ValueError):
    pass


def _key(model: str, dims: int | None, input_type: str, text: str) -> str:
    return hashlib.sha256(f"{model}|{dims or 'auto'}|{input_type}|{text}".encode("utf-8", errors="replace")).hexdigest()


def _pack(vec: list[float]) -> bytes:
    return array("f", vec).tobytes()


def _unpack(b: bytes) -> list[float]:
    a = array("f")
    a.frombytes(b)
    return a.tolist()


class DenseEmbedder:
    def __init__(self, provider: NvidiaProvider | None = None):
        self.provider = provider or get_provider()
        self.s = get_settings()

    @property
    def model(self) -> str:
        return self.s.dense_embedding_model

    async def dimensions(self) -> int:
        return await self.provider.embedding_dimensions()

    async def embed_passages(self, texts: list[str], tracker: UsageTracker | None = None) -> tuple[list[list[float]], int]:
        """Return (vectors, cache_hits)."""
        for t in texts:
            if estimate_tokens(t) > self.s.dense_embedding_max_input_tokens:
                raise EmbeddingInputTooLarge("Chunk exceeds the embedding input limit; it must be split before embedding")
        dims = self.s.dense_embedding_dimensions
        keys = [_key(self.model, dims, "passage", t) for t in texts]
        cached: dict[str, list[float]] = {}
        with session_scope() as db:
            for i in range(0, len(keys), 500):
                for row in db.scalars(select(EmbeddingCache).where(EmbeddingCache.key.in_(keys[i:i + 500]))):
                    cached[row.key] = _unpack(row.vector)
        missing = [i for i, k in enumerate(keys) if k not in cached]
        if missing:
            vectors = await self.provider.embed([texts[i] for i in missing], "passage", tracker=tracker)
            expected = await self.provider.embedding_dimensions()
            with session_scope() as db:
                for i, v in zip(missing, vectors):
                    if len(v) != expected:
                        raise ValueError("Embedding dimension changed mid-run")
                    cached[keys[i]] = v
                    db.merge(EmbeddingCache(key=keys[i], model=self.model, dimensions=len(v), vector=_pack(v)))
        return [cached[k] for k in keys], len(texts) - len(missing)

    async def embed_query(self, text: str, tracker: UsageTracker | None = None) -> list[float]:
        text = text[:8000]
        return (await self.provider.embed([text], "query", tracker=tracker, node="query_embedding"))[0]
