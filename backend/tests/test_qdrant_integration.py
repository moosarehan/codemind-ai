"""Integration: Qdrant hybrid (dense + sparse BM25, RRF) retrieval with mandatory scope filters.

Requires the local Qdrant server (QDRANT_URL). Uses synthetic dense vectors for the *storage /
isolation* test only - the application itself always uses NVIDIA embeddings."""
from __future__ import annotations

import math

import pytest
from qdrant_client import models

from app.embeddings import sparse
from app.retrieval.hybrid import RetrievalScope, scope_filter
from app.vectorstore.qdrant_client import DENSE, SPARSE, ensure_collection, get_qdrant, qdrant_healthy

pytestmark = pytest.mark.qdrant
COLL = "pytest_codemind_isolation"


@pytest.fixture(scope="module")
def coll():
    ok, msg = qdrant_healthy()
    if not ok:
        pytest.skip(f"Qdrant not reachable: {msg}")
    c = get_qdrant()
    if c.collection_exists(COLL):
        c.delete_collection(COLL)
    ensure_collection(COLL, 4)
    yield COLL
    c.delete_collection(COLL)


def vec(i):
    v = [math.sin(i + k) for k in range(4)]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def test_hybrid_rrf_respects_repository_snapshot_isolation(coll):
    docs = [
        ("ws1", "repoA", "s1", "def validate_token(token): check expiry"),
        ("ws1", "repoA", "s1", "def hash_password(p): pbkdf2"),
        ("ws1", "repoA", "s0", "def validate_token(token): old version"),
        ("ws2", "repoB", "s9", "def validate_token(token): other tenant secret code"),
    ]
    texts = [d[3] for d in docs]
    sp = sparse.encode_documents(texts)
    pts = [models.PointStruct(id=i + 1, vector={DENSE: vec(i), SPARSE: sp[i]},
                              payload={"workspace_id": w, "repository_id": r, "snapshot_id": s, "chunk_id": f"c{i}",
                                       "source_type": "SOURCE_CODE"})
           for i, (w, r, s, _) in enumerate(docs)]
    get_qdrant().upsert(coll, pts, wait=True)
    scope = RetrievalScope("ws1", "repoA", "s1", coll)
    flt = scope_filter(scope, ["SOURCE_CODE"])
    res = get_qdrant().query_points(
        coll, prefetch=[models.Prefetch(query=vec(0), using=DENSE, filter=flt, limit=30),
                        models.Prefetch(query=sparse.encode_query("validate_token"), using=SPARSE, filter=flt, limit=30)],
        query=models.FusionQuery(fusion=models.Fusion.RRF), query_filter=flt, limit=10, with_payload=True)
    ids = [p.payload["chunk_id"] for p in res.points]
    assert ids[0] == "c0"  # exact identifier + dense agree
    assert "c2" not in ids and "c3" not in ids  # other snapshot / other tenant never returned
    assert all(p.payload["repository_id"] == "repoA" and p.payload["snapshot_id"] == "s1" for p in res.points)


def test_sparse_identifier_variants():
    q = sparse.identifier_variants("validateToken and get_current_user in /api/auth/login")
    assert "validate token" in q and "get current user" in q and "api auth login" in q
