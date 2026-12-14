"""Dependency-graph retrieval tools that turn structured relationships into citable evidence.

Relationship evidence is produced from SQLite edges (never from the LLM). Each item states the
resolution status so the generator can separate confirmed relationships from potential ones.
"""
from __future__ import annotations

from sqlalchemy import select

from app.database.models import Chunk
from app.database.session import session_scope
from app.intelligence import impact_analysis as ia
from app.retrieval.evidence import Evidence, chunk_to_evidence
from app.retrieval.hybrid import RetrievalScope
from app.retrieval.symbol_search import find_symbols


def _chunk_for_symbol(db, snapshot_id: str, sym: dict) -> Chunk | None:
    rows = db.scalars(select(Chunk).where(Chunk.snapshot_id == snapshot_id, Chunk.file_path == sym["file_path"],
                                          Chunk.start_line <= sym["end_line"], Chunk.end_line >= sym["start_line"])
                      .order_by(Chunk.start_line)).all()
    exact = [c for c in rows if c.qualified_symbol_name == sym["qualified_name"]]
    return (exact or rows or [None])[0]


def dependency_evidence(scope: RetrievalScope, symbol_name: str, want: set[str], depth: int = 2) -> list[Evidence]:
    """want ⊆ {'callers','callees','impact','tests'}"""
    syms = [s for s in find_symbols(scope.snapshot_id, symbol_name, limit=3) if s.symbol_type != "module"]
    out: list[Evidence] = []
    with session_scope() as db:
        for s in syms[:2]:
            lines = [f"Structured dependency analysis for {s.qualified_name} ({s.symbol_type}) defined in "
                     f"{s.file_path} lines {s.start_line}-{s.end_line}. Status RESOLVED = established by import/scope "
                     f"resolution; POSSIBLE = heuristic name match; UNRESOLVED = target not found in the repository."]
            related_syms: list[dict] = []
            if "callers" in want or "impact" in want:
                cs = ia.callers(db, scope.snapshot_id, s.id, limit=30)
                lines.append(f"\nCallers / referencing symbols ({len(cs)}):")
                for c in cs:
                    sym = c["symbol"] or {}
                    lines.append(f"- {sym.get('qualified_name', '?')} {c['rel']} it [{c['status']}] at {c['evidence_file']}:{c['evidence_line']}")
                    if sym:
                        related_syms.append(sym)
            if "callees" in want:
                ce = ia.callees(db, scope.snapshot_id, s.id, limit=40)
                lines.append(f"\nCalls / references made by {s.name} ({len(ce)}):")
                for c in ce:
                    tgt = (c["symbol"] or {}).get("qualified_name") or c["target_name"]
                    lines.append(f"- {c['rel']} {tgt} [{c['status']}] at {c['evidence_file']}:{c['evidence_line']}")
                    if c["symbol"] and c["status"] == "RESOLVED":
                        related_syms.append(c["symbol"])
            if "impact" in want:
                imp = ia.impact(db, scope.snapshot_id, s.id, depth=depth)
                lines.append(f"\nTransitive impact (depth <= {depth}):")
                lines.append("Confirmed (all edges RESOLVED): " + (", ".join(
                    f"{i['symbol']['qualified_name']} ({i['symbol']['file_path']})" for i in imp["confirmed"][:25]) or "none"))
                lines.append("Potential (includes heuristic edges): " + (", ".join(
                    f"{i['symbol']['qualified_name']} ({i['symbol']['file_path']})" for i in imp["potential"][:25]) or "none"))
                if imp["exposed_routes"]:
                    lines.append("Exposed API routes: " + ", ".join(r["qualified_name"] for r in imp["exposed_routes"]))
                lines.append("Affected files: " + ", ".join(imp["affected_files"][:30]))
                lines.append(imp["note"])
            if "tests" in want or "impact" in want:
                tests = ia.related_tests(db, scope.snapshot_id, s.id)
                lines.append(f"\nRelated tests ({len(tests)}):")
                for t in tests[:20]:
                    lines.append(f"- {t['qualified_name']} at {t['file_path']}:{t['start_line']} "
                                 f"({'direct' if t['distance'] == 1 else 'via caller'}, {'confirmed' if t['confirmed'] else 'possible'})")
                    related_syms.append({"qualified_name": t["qualified_name"], "file_path": t["file_path"],
                                         "start_line": t["start_line"], "end_line": t["end_line"]})
            out.append(Evidence(source_type="DEPENDENCY", retrieval_method="dependency_graph", content="\n".join(lines),
                                snapshot_id=scope.snapshot_id, file_path=s.file_path, start_line=s.start_line,
                                end_line=s.end_line, symbol=s.name, qualified_symbol=s.qualified_name,
                                metadata={"chunk_kind": "dependency_report", "symbol_id": s.id}))
            # the symbol's own code + code of the most relevant related symbols
            own = _chunk_for_symbol(db, scope.snapshot_id, {"file_path": s.file_path, "start_line": s.start_line,
                                                            "end_line": s.end_line, "qualified_name": s.qualified_name})
            if own:
                out.append(chunk_to_evidence(own, "dependency_target"))
            seen = set()
            for rs in related_syms[:10]:
                key = rs.get("qualified_name")
                if key in seen or not rs.get("file_path"):
                    continue
                seen.add(key)
                ch = _chunk_for_symbol(db, scope.snapshot_id, rs)
                if ch:
                    ev = chunk_to_evidence(ch, "dependency_related")
                    ev.metadata["related_to"] = s.qualified_name
                    out.append(ev)
    return out
