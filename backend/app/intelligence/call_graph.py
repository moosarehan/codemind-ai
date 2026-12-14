"""Build the symbol table and dependency edges for a snapshot from per-file analyses.

Resolution statuses:
* RESOLVED   - the target is an internal symbol established through scope/import resolution.
* POSSIBLE   - a heuristic match (unique/ambiguous name match, attribute call on an unknown
               object, naming-convention test link). Confidence < 0.6.
* UNRESOLVED - a reference whose target could not be found internally (external library,
               dynamic dispatch, reflection...). target_symbol_id is NULL.
Dynamic features (monkey patching, getattr, DI containers, dynamically built calls) are not
modelled; results must not be presented as complete static analysis.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass

from app.intelligence.imports import import_table, module_index

MAX_EDGES_PER_FILE = 4000


def symbol_id(snapshot_id: str, qualified_name: str, file_path: str, start_line: int) -> str:
    return hashlib.sha256(f"{snapshot_id}|{qualified_name}|{file_path}|{start_line}".encode()).hexdigest()[:40]


@dataclass
class EdgeDraft:
    source: str
    target: str | None
    target_name: str
    rel: str
    file: str
    line: int
    status: str
    confidence: float


def _norm_route(path: str) -> str:
    path = re.sub(r"\{[^}]+\}|:[A-Za-z_]\w*|\$\{[^}]+\}", "{}", path.split("?")[0])
    return "/" + path.strip("/")


def build_graph(snapshot_id: str, analyses: dict[str, dict], test_paths: set[str]) -> tuple[list[dict], list[EdgeDraft]]:
    symbols: list[dict] = []
    qname_to_id: dict[str, str] = {}
    by_name: dict[str, list[str]] = defaultdict(list)
    sym_by_id: dict[str, dict] = {}
    for path, a in analyses.items():
        for s in a.get("symbols", []):
            sid = symbol_id(snapshot_id, s["qualified_name"], path, s["start_line"])
            row = {**s, "id": sid, "file_path": path, "language": a.get("language"),
                   "is_test": bool(s.get("is_test")) or (path in test_paths and s["symbol_type"] != "module" and s["name"].lower().startswith("test"))}
            if path in test_paths and s["symbol_type"] == "module":
                row["is_test"] = True
            symbols.append(row)
            sym_by_id[sid] = row
            qname_to_id.setdefault(s["qualified_name"], sid)
            if s["symbol_type"] != "module":
                by_name[s["name"]].append(sid)
        for r in a.get("routes", []):
            rq = f"ROUTE {r['method']} {r['path']}"
            sid = symbol_id(snapshot_id, rq, path, r["line"])
            row = {"id": sid, "qualified_name": rq, "name": f"{r['method']} {r['path']}", "symbol_type": "route",
                   "start_line": r["line"], "end_line": r["line"], "signature": f"{r['method']} {r['path']}",
                   "parent": r["handler"], "docstring": None, "is_test": False, "file_path": path,
                   "language": a.get("language"), "meta": {"method": r["method"], "path": r["path"],
                                                            "norm_path": _norm_route(r["path"])}}
            symbols.append(row)
            sym_by_id[sid] = row
    # parent links
    for row in symbols:
        if row.get("parent") and row["symbol_type"] != "module":
            row["parent_symbol_id"] = qname_to_id.get(row["parent"])
    modules = module_index(analyses)
    model_ids = {s["id"] for s in symbols if (s.get("meta") or {}).get("is_model")}
    routes = [s for s in symbols if s["symbol_type"] == "route"]

    edges: list[EdgeDraft] = []
    for path, a in analyses.items():
        if a.get("analysis_level") != "full":
            # symbols-only languages: structural DEFINES edges only
            for s in a.get("symbols", []):
                if s.get("parent"):
                    src = qname_to_id.get(s["parent"])
                    tgt = qname_to_id.get(s["qualified_name"])
                    if src and tgt:
                        edges.append(EdgeDraft(src, tgt, s["qualified_name"], "DEFINES", path, s["start_line"], "RESOLVED", 1.0))
            continue
        file_edges: list[EdgeDraft] = []
        module_sid = qname_to_id.get(a["module"])
        table = import_table(a, qname_to_id, modules)
        local_defs = {s["name"]: s["qualified_name"] for s in a.get("symbols", []) if s.get("parent") == a["module"]}
        classes = {s["qualified_name"] for s in a.get("symbols", []) if s["symbol_type"] == "class"}

        def resolve(name: str, caller_q: str) -> tuple[str | None, str, float, str]:
            """Return (target symbol id, status, confidence, display name)."""
            head, _, rest = name.partition(".")
            if head in ("self", "this", "cls") and rest and "." not in rest:
                # method on the enclosing class
                parts = caller_q.split(".")
                for i in range(len(parts) - 1, 0, -1):
                    cq = ".".join(parts[:i])
                    if cq in classes:
                        t = qname_to_id.get(f"{cq}.{rest}")
                        if t:
                            return t, "RESOLVED", 0.9, f"{cq}.{rest}"
                        break
                return _by_name(rest, 0.4)
            if not rest:
                if head in local_defs and local_defs[head] in qname_to_id:
                    return qname_to_id[local_defs[head]], "RESOLVED", 0.95, local_defs[head]
                if head in table:
                    resolved, kind, raw = table[head]
                    if resolved and resolved in qname_to_id:
                        return qname_to_id[resolved], "RESOLVED", 0.9, resolved
                    if kind == "external":
                        return None, "UNRESOLVED", 0.0, raw
                return _by_name(head, 0.5)
            if head in table:
                resolved, kind, raw = table[head]
                if resolved and kind == "module":
                    cand = f"{resolved}.{rest}"
                    if cand in qname_to_id:
                        return qname_to_id[cand], "RESOLVED", 0.9, cand
                if resolved and kind == "symbol":  # Class.method via imported class
                    cand = f"{resolved}.{rest}"
                    if cand in qname_to_id:
                        return qname_to_id[cand], "RESOLVED", 0.85, cand
                if kind == "external":
                    return None, "UNRESOLVED", 0.0, f"{raw}.{rest}"
            if head in local_defs:
                cand = f"{local_defs[head]}.{rest}"
                if cand in qname_to_id:
                    return qname_to_id[cand], "RESOLVED", 0.85, cand
            last = name.split(".")[-1].rstrip("()")
            return _by_name(last, 0.35)

        def _by_name(n: str, base_conf: float) -> tuple[str | None, str, float, str]:
            cands = [c for c in by_name.get(n, []) if sym_by_id[c]["symbol_type"] != "route"]
            if len(cands) == 1:
                return cands[0], "POSSIBLE", base_conf, sym_by_id[cands[0]]["qualified_name"]
            if 1 < len(cands) <= 3:
                return cands[0], "POSSIBLE", round(base_conf / len(cands), 2), sym_by_id[cands[0]]["qualified_name"]
            return None, "UNRESOLVED", 0.0, n

        # IMPORTS (module -> imported internal symbol/module)
        if module_sid:
            for imp in a.get("imports", []):
                resolved, kind, raw = table.get(imp["local"], (None, "external", imp["target"]))
                if resolved:
                    tgt = qname_to_id.get(resolved)
                    file_edges.append(EdgeDraft(module_sid, tgt, resolved, "IMPORTS", path, imp["line"],
                                                "RESOLVED" if tgt else "UNRESOLVED", 0.95 if tgt else 0.0))
                else:
                    file_edges.append(EdgeDraft(module_sid, None, raw, "IMPORTS", path, imp["line"], "UNRESOLVED", 0.0))
        # DEFINES
        for s in a.get("symbols", []):
            if s.get("parent") and qname_to_id.get(s["parent"]) and qname_to_id.get(s["qualified_name"]):
                file_edges.append(EdgeDraft(qname_to_id[s["parent"]], qname_to_id[s["qualified_name"]], s["qualified_name"],
                                            "DEFINES", path, s["start_line"], "RESOLVED", 1.0))
        # INHERITS
        for inh in a.get("inherits", []):
            src = qname_to_id.get(inh["cls"])
            if not src:
                continue
            tgt, status, conf, disp = resolve(inh["base"], inh["cls"])
            file_edges.append(EdgeDraft(src, tgt, disp, "INHERITS", path, inh["line"], status, conf))
        # CALLS / USES_MODEL / TESTS
        seen: set[tuple] = set()
        for call in a.get("calls", []):
            src = qname_to_id.get(call["caller"])
            if not src:
                continue
            tgt, status, conf, disp = resolve(call["callee"], call["caller"])
            key = (src, tgt or disp, "CALLS")
            if key in seen:
                continue
            seen.add(key)
            rel = "CALLS"
            if tgt in model_ids:
                rel = "USES_MODEL"
            file_edges.append(EdgeDraft(src, tgt, disp, rel, path, call["line"], status, conf))
            caller_row = sym_by_id.get(src)
            if caller_row and caller_row.get("is_test") and tgt and not sym_by_id[tgt].get("is_test"):
                file_edges.append(EdgeDraft(src, tgt, disp, "TESTS", path, call["line"], status, conf))
        for ref in a.get("refs", []):
            src = qname_to_id.get(ref["caller"])
            if not src:
                continue
            tgt, status, conf, disp = resolve(ref["name"], ref["caller"])
            if not tgt:
                continue  # unresolved bare-name references are noise; skip
            rel = "USES_MODEL" if tgt in model_ids else "REFERENCES"
            key = (src, tgt, rel)
            if key in seen:
                continue
            seen.add(key)
            file_edges.append(EdgeDraft(src, tgt, disp, rel, path, ref["line"], status, conf))
            caller_row = sym_by_id.get(src)
            if caller_row and caller_row.get("is_test") and not sym_by_id[tgt].get("is_test"):
                file_edges.append(EdgeDraft(src, tgt, disp, "TESTS", path, ref["line"], status, conf))
        # EXPOSES_ROUTE (handler -> route)
        for r in a.get("routes", []):
            h = qname_to_id.get(r["handler"])
            rq = f"ROUTE {r['method']} {r['path']}"
            rid = symbol_id(snapshot_id, rq, path, r["line"])
            if h:
                file_edges.append(EdgeDraft(h, rid, rq, "EXPOSES_ROUTE", path, r["line"], "RESOLVED", 1.0))
        # API consumers (frontend call -> backend route), matched on normalized path suffix
        for ac in a.get("api_calls", []):
            src = qname_to_id.get(ac["caller"])
            if not src:
                continue
            norm = _norm_route(ac["path"])
            matches = [rt for rt in routes if norm.endswith(rt["meta"]["norm_path"]) and rt["meta"]["norm_path"] != "/"
                       and (ac["method"] == rt["meta"]["method"] or rt["meta"]["method"] == "ANY")]
            for rt in matches[:3]:
                exact = norm == rt["meta"]["norm_path"]
                status = "RESOLVED" if exact and len(matches) == 1 else "POSSIBLE"
                conf = 0.8 if exact else 0.5
                file_edges.append(EdgeDraft(src, rt["id"], rt["qualified_name"], "REFERENCES", path, ac["line"], status, conf))
                # link the consumer to the route's handler so impact/test traversal flows through HTTP calls
                handler_id = qname_to_id.get(rt.get("parent") or "")
                if handler_id:
                    file_edges.append(EdgeDraft(src, handler_id, rt["parent"], "REFERENCES", path, ac["line"], status, conf))
                    caller_row = sym_by_id.get(src)
                    if caller_row and caller_row.get("is_test"):
                        file_edges.append(EdgeDraft(src, handler_id, rt["parent"], "TESTS", path, ac["line"], status, conf))
            if not matches:
                file_edges.append(EdgeDraft(src, None, f"HTTP {ac['method']} {ac['path']}", "REFERENCES", path, ac["line"],
                                            "UNRESOLVED", 0.0))
        edges.extend(file_edges[:MAX_EDGES_PER_FILE])

    # naming-convention test links: test_login_* -> login (POSSIBLE) when no explicit TESTS edge exists
    tested = {(e.source, e.target) for e in edges if e.rel == "TESTS"}
    for s in symbols:
        if not s.get("is_test") or s["symbol_type"] not in ("function", "method"):
            continue
        base = re.sub(r"^test_?", "", s["name"], flags=re.I)
        for cand_name in {base, base.split("_")[0]}:
            for tid in by_name.get(cand_name, [])[:2]:
                if not sym_by_id[tid].get("is_test") and (s["id"], tid) not in tested:
                    edges.append(EdgeDraft(s["id"], tid, sym_by_id[tid]["qualified_name"], "TESTS", s["file_path"],
                                           s["start_line"], "POSSIBLE", 0.3))
                    tested.add((s["id"], tid))
    return symbols, edges
