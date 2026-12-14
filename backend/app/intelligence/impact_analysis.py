"""Bounded traversals over the SQLite dependency graph (recursive CTEs).

Impact analysis walks *incoming* dependency edges (who calls / references / imports / inherits /
tests the symbol) up to a depth limit. A path is "confirmed" only when every edge on it is
RESOLVED; otherwise it is reported as "potential".
"""
from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session

IMPACT_RELS = ("CALLS", "REFERENCES", "IMPORTS", "INHERITS", "USES_MODEL", "TESTS", "IMPLEMENTS")


def _symbol_rows(db: Session, ids: list[str]) -> dict[str, dict]:
    if not ids:
        return {}
    out = {}
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        params = {f"i{j}": v for j, v in enumerate(part)}
        rows = db.execute(text(
            f"SELECT id, qualified_name, name, symbol_type, file_path, start_line, end_line, signature, is_test "
            f"FROM symbols WHERE id IN ({','.join(':' + k for k in params)})"), params).mappings()
        for r in rows:
            out[r["id"]] = dict(r)
    return out


def callers(db: Session, snapshot_id: str, symbol_id: str, limit: int = 100) -> list[dict]:
    rows = db.execute(text(
        "SELECT source_symbol_id AS sid, relationship_type AS rel, resolution_status AS status, confidence, "
        "evidence_file, evidence_line FROM dependency_edges WHERE snapshot_id=:s AND target_symbol_id=:t "
        "AND relationship_type IN ('CALLS','REFERENCES','USES_MODEL') LIMIT :l"),
        {"s": snapshot_id, "t": symbol_id, "l": limit}).mappings().all()
    syms = _symbol_rows(db, [r["sid"] for r in rows])
    return [{**dict(r), "symbol": syms.get(r["sid"])} for r in rows]


def callees(db: Session, snapshot_id: str, symbol_id: str, limit: int = 100) -> list[dict]:
    rows = db.execute(text(
        "SELECT target_symbol_id AS sid, target_name, relationship_type AS rel, resolution_status AS status, confidence, "
        "evidence_file, evidence_line FROM dependency_edges WHERE snapshot_id=:s AND source_symbol_id=:t "
        "AND relationship_type IN ('CALLS','REFERENCES','USES_MODEL','INHERITS','EXPOSES_ROUTE') LIMIT :l"),
        {"s": snapshot_id, "t": symbol_id, "l": limit}).mappings().all()
    syms = _symbol_rows(db, [r["sid"] for r in rows if r["sid"]])
    return [{**dict(r), "symbol": syms.get(r["sid"]) if r["sid"] else None} for r in rows]


def related_tests(db: Session, snapshot_id: str, symbol_id: str, depth: int = 2) -> list[dict]:
    """Tests that exercise the symbol directly, or exercise one of its (resolved) callers."""
    rows = db.execute(text("""
        WITH RECURSIVE up(sid, d, path_status) AS (
            SELECT :t, 0, 'RESOLVED'
            UNION
            SELECT e.source_symbol_id, up.d + 1,
                   CASE WHEN e.resolution_status='RESOLVED' AND up.path_status='RESOLVED' THEN 'RESOLVED' ELSE 'POSSIBLE' END
            FROM dependency_edges e JOIN up ON e.target_symbol_id = up.sid
            WHERE e.snapshot_id=:s AND up.d < :depth AND e.relationship_type IN ('CALLS','TESTS','REFERENCES')
        )
        SELECT s.id, s.qualified_name, s.file_path, s.start_line, s.end_line, MIN(up.d) AS distance,
               MAX(CASE WHEN up.path_status='RESOLVED' THEN 1 ELSE 0 END) AS confirmed
        FROM up JOIN symbols s ON s.id = up.sid
        WHERE s.is_test = 1 AND s.symbol_type IN ('function','method')
        GROUP BY s.id ORDER BY distance, s.file_path LIMIT 60
    """), {"s": snapshot_id, "t": symbol_id, "depth": depth}).mappings().all()
    return [dict(r) for r in rows]


def impact(db: Session, snapshot_id: str, symbol_id: str, depth: int = 3, limit: int = 200) -> dict:
    rows = db.execute(text("""
        WITH RECURSIVE up(sid, d, path_status, via) AS (
            SELECT :t, 0, 'RESOLVED', ''
            UNION
            SELECT e.source_symbol_id, up.d + 1,
                   CASE WHEN e.resolution_status='RESOLVED' AND up.path_status='RESOLVED' THEN 'RESOLVED' ELSE 'POSSIBLE' END,
                   e.relationship_type
            FROM dependency_edges e JOIN up ON e.target_symbol_id = up.sid
            WHERE e.snapshot_id=:s AND up.d < :depth
              AND e.relationship_type IN ('CALLS','REFERENCES','IMPORTS','INHERITS','USES_MODEL','TESTS','IMPLEMENTS')
        )
        SELECT sid, MIN(d) AS distance, MAX(CASE WHEN path_status='RESOLVED' THEN 1 ELSE 0 END) AS confirmed,
               GROUP_CONCAT(DISTINCT via) AS via
        FROM up WHERE d > 0 GROUP BY sid ORDER BY distance LIMIT :l
    """), {"s": snapshot_id, "t": symbol_id, "depth": depth, "l": limit}).mappings().all()
    syms = _symbol_rows(db, [r["sid"] for r in rows])
    confirmed, potential, modules, tests = [], [], set(), []
    for r in rows:
        s = syms.get(r["sid"])
        if not s:
            continue
        item = {"symbol": s, "distance": r["distance"], "via": r["via"]}
        (confirmed if r["confirmed"] else potential).append(item)
        modules.add(s["file_path"])
        if s["is_test"] and s["symbol_type"] in ("function", "method"):
            tests.append(item)
    routes = db.execute(text(
        "SELECT s.id, s.qualified_name, s.file_path, s.start_line FROM dependency_edges e JOIN symbols s ON s.id=e.target_symbol_id "
        "WHERE e.snapshot_id=:s AND e.relationship_type='EXPOSES_ROUTE' AND e.source_symbol_id IN "
        "(SELECT :t UNION SELECT source_symbol_id FROM dependency_edges WHERE snapshot_id=:s AND target_symbol_id=:t "
        " AND relationship_type='CALLS' AND resolution_status='RESOLVED')"),
        {"s": snapshot_id, "t": symbol_id}).mappings().all()
    return {"confirmed": confirmed, "potential": potential, "affected_files": sorted(modules),
            "related_tests": tests, "exposed_routes": [dict(r) for r in routes],
            "note": "Static analysis only: dynamic dispatch, reflection, dependency-injection containers and dynamically "
                    "constructed calls are not modelled. 'Potential' entries rely on heuristic name matches."}


def neighborhood(db: Session, snapshot_id: str, symbol_id: str, depth: int = 1, max_nodes: int = 60) -> dict:
    """Bounded subgraph (both directions) for visualization."""
    nodes = {symbol_id}
    frontier = {symbol_id}
    edges: list[dict] = []
    seen_edges: set[int] = set()
    for _ in range(max(1, min(depth, 3))):
        if not frontier or len(nodes) >= max_nodes:
            break
        params = {f"f{i}": v for i, v in enumerate(frontier)}
        ph = ",".join(":" + k for k in params)
        rows = db.execute(text(
            f"SELECT id, source_symbol_id, target_symbol_id, target_name, relationship_type, resolution_status, confidence "
            f"FROM dependency_edges WHERE snapshot_id=:s AND relationship_type != 'DEFINES' AND target_symbol_id IS NOT NULL "
            f"AND (source_symbol_id IN ({ph}) OR target_symbol_id IN ({ph})) LIMIT 400"),
            {"s": snapshot_id, **params}).mappings().all()
        nxt = set()
        for r in rows:
            if r["id"] in seen_edges:
                continue
            for n in (r["source_symbol_id"], r["target_symbol_id"]):
                if n not in nodes and len(nodes) < max_nodes:
                    nodes.add(n)
                    nxt.add(n)
            if r["source_symbol_id"] in nodes and r["target_symbol_id"] in nodes:
                seen_edges.add(r["id"])
                edges.append(dict(r))
        frontier = nxt
    syms = _symbol_rows(db, list(nodes))
    return {"nodes": list(syms.values()), "edges": edges, "truncated": len(nodes) >= max_nodes}
