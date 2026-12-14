"""Deterministic lightweight reranker (optional).

Boosts candidates whose symbol name, qualified name or file path exactly contains identifiers or
paths mentioned in the query, keeping RRF order otherwise. It is deliberately simple and
inspectable; relevance is judged later by the ISREL grader, not by this score.
"""
from __future__ import annotations

import re

from app.retrieval.evidence import Evidence

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}|/[\w/\-{}.]+")
_STOP = {"the", "and", "for", "what", "where", "which", "how", "why", "does", "this", "that", "with", "from", "are",
         "function", "class", "file", "code", "repository", "project", "implemented", "defined", "used"}


def query_identifiers(query: str) -> set[str]:
    out = set()
    for tok in _IDENT.findall(query):
        low = tok.lower()
        if low in _STOP:
            continue
        if "_" in tok or any(c.isupper() for c in tok[1:]) or tok.startswith("/") or "." in tok:
            out.add(low)
    return out


def rerank(query: str, items: list[Evidence]) -> list[Evidence]:
    idents = query_identifiers(query)
    if not idents:
        return items
    scored = []
    for pos, ev in enumerate(items):
        boost = 0.0
        sym = (ev.symbol or "").lower()
        qsym = (ev.qualified_symbol or "").lower()
        path = (ev.file_path or "").lower()
        for ident in idents:
            if ident == sym or qsym.endswith("." + ident):
                boost += 3
            elif ident in path:
                boost += 1.5
            elif ident in ev.content.lower():
                boost += 0.5
        scored.append((-(boost) + pos * 0.15, pos, ev))
    scored.sort(key=lambda x: (x[0], x[1]))
    for i, (_, _, ev) in enumerate(scored):
        ev.metadata["rerank_position"] = i + 1
    return [ev for _, _, ev in scored]
