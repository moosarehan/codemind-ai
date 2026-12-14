"""Import tables: map each file's local names to fully-qualified internal targets."""
from __future__ import annotations


def module_index(analyses: dict[str, dict]) -> dict[str, str]:
    """module qualified name -> file path (for internal modules only)."""
    return {a["module"]: path for path, a in analyses.items()}


def resolve_target(target: str, qname_to_id: dict[str, str], modules: dict[str, str]) -> tuple[str | None, str]:
    """Resolve a dotted import target to a symbol/module qualified name.

    Tries the exact name, then progressively strips leading package components (handles
    `src.`-rooted layouts and absolute-vs-relative import roots), then JS default exports.
    Returns (qualified_name or None, kind) where kind is symbol|module|external.
    """
    candidates = [target]
    parts = target.split(".")
    for i in range(1, min(len(parts) - 1, 3)):
        candidates.append(".".join(parts[i:]))
    for cand in candidates:
        if cand in qname_to_id:
            return cand, "symbol"
        if cand in modules:
            return cand, "module"
        if cand.endswith(".default"):
            mod = cand[: -len(".default")]
            if mod in modules:
                return mod, "module"
    # suffix match on module names (e.g. import "services.auth" when module is "backend.app.services.auth")
    for mod in modules:
        if mod.endswith("." + target) or target.endswith("." + mod):
            return mod, "module"
        tail = target.rsplit(".", 1)
        if len(tail) == 2 and mod.endswith("." + tail[0]) and f"{mod}.{tail[1]}" in qname_to_id:
            return f"{mod}.{tail[1]}", "symbol"
    return None, "external"


def import_table(analysis: dict, qname_to_id: dict[str, str], modules: dict[str, str]) -> dict[str, tuple[str | None, str, str]]:
    """local name -> (resolved qualified name | None, kind, raw target)."""
    table: dict[str, tuple[str | None, str, str]] = {}
    for imp in analysis.get("imports", []):
        resolved, kind = resolve_target(imp["target"], qname_to_id, modules)
        table[imp["local"]] = (resolved, kind, imp["target"])
    return table
