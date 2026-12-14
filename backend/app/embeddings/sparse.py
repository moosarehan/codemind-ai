"""Local BM25 sparse encoding with FastEmbed (Qdrant/bm25) - lexical only, never dense semantics.

Identifier-aware normalization: the original text is kept verbatim (so exact identifiers such as
`validate_token` or `/api/auth/login` still match as whole tokens) and split variants of code
identifiers are appended (`validateToken` -> `validate token`, `validate_token` -> `validate
token`), so both exact and partial identifier queries hit. The same function is applied to
documents and queries.
"""
from __future__ import annotations

import re
import threading

from qdrant_client import models

from app.core.config import get_settings

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_PATHISH = re.compile(r"[\w.\-]+(?:/[\w.\-{}:]+)+")

_lock = threading.Lock()
_model = None


def identifier_variants(text: str, limit: int = 4000) -> str:
    extra: list[str] = []
    seen: set[str] = set()
    for m in _IDENT.finditer(text):
        tok = m.group(0)
        if tok in seen:
            continue
        seen.add(tok)
        parts = [p for p in re.split(r"_+", _CAMEL.sub("_", tok)) if p]
        if len(parts) > 1:
            extra.append(" ".join(p.lower() for p in parts))
            extra.append("".join(p.lower() for p in parts))
        if len(extra) > limit:
            break
    for m in _PATHISH.finditer(text):
        segs = [s for s in re.split(r"[/.{}:\-]+", m.group(0)) if s]
        if len(segs) > 1:
            extra.append(" ".join(segs))
    return text + ("\n" + " ".join(extra) if extra else "")


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from fastembed import SparseTextEmbedding

            cache = get_settings().project_root / "data" / "models" / "fastembed"
            cache.mkdir(parents=True, exist_ok=True)
            _model = SparseTextEmbedding(get_settings().sparse_embedding_model, cache_dir=str(cache))
        return _model


def encode_documents(texts: list[str]) -> list[models.SparseVector]:
    if not texts:
        return []
    m = _get_model()
    out = []
    for emb in m.embed([identifier_variants(t) for t in texts], batch_size=64):
        out.append(models.SparseVector(indices=emb.indices.tolist(), values=emb.values.tolist()))
    return out


def encode_query(text: str) -> models.SparseVector:
    m = _get_model()
    emb = next(iter(m.query_embed(identifier_variants(text))))
    return models.SparseVector(indices=emb.indices.tolist(), values=emb.values.tolist())
