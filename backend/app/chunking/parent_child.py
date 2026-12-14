"""Strategy B support: resolve parent/child relationships between chunk drafts into stable ids.

The AST chunker links children to parents with file-local keys; at persistence time those keys
are mapped to deterministic chunk ids so that retrieval can fetch precise child chunks first and
expand to the bounded parent (class header) or sibling segments only when needed.
"""
from __future__ import annotations

from app.loaders.base import ChunkDraft


def link_parent_ids(drafts: list[ChunkDraft], ids: list[str]) -> list[str | None]:
    """Return the parent chunk id for each draft (aligned with ``ids``)."""
    key_to_id = {d.local_key: cid for d, cid in zip(drafts, ids) if d.local_key}
    return [key_to_id.get(d.parent_chunk_key) if d.parent_chunk_key else None for d in drafts]


def segment_groups(drafts: list[ChunkDraft]) -> dict[str, list[int]]:
    """Group indices of oversized-function segments by their shared parent symbol."""
    groups: dict[str, list[int]] = {}
    for i, d in enumerate(drafts):
        if d.chunk_kind.endswith("_segment") and d.qualified_symbol_name:
            groups.setdefault(d.qualified_symbol_name, []).append(i)
    return groups
