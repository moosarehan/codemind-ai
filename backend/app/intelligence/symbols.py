"""Per-file symbol and raw-reference extraction.

Output (a JSON-serialisable ``FileAnalysis`` dict, stored on the repository_files row so that
incremental indexing can re-resolve dependencies without reparsing unchanged files):

    {
      "module": "app.auth.service", "language": "python", "analysis_level": "full" | "symbols_only",
      "symbols":  [{qualified_name, name, symbol_type, start_line, end_line, signature, parent, docstring, is_test, meta}],
      "imports":  [{local, target, line, kind}],           # local alias -> fully qualified target
      "calls":    [{caller, callee, line}],                # raw callee expressions inside a symbol
      "refs":     [{caller, name, line}],                  # non-call name references (models, DI deps)
      "inherits": [{cls, base, line}],
      "routes":   [{handler, method, path, line}],
      "api_calls":[{caller, method, path, line}],          # frontend HTTP calls to backend routes
    }

Python uses the built-in ``ast`` module (precise names, decorators, inheritance); JS/TS uses
Tree-sitter; other languages get symbols only. Nothing here claims completeness for dynamic
dispatch, reflection, dependency injection containers or dynamically constructed calls.
"""
from __future__ import annotations

import ast
import re
from typing import Any

from tree_sitter import Node

from app.ingestion.classifier import is_test_path
from app.intelligence.parser import SPECS, classify_node, namespace_items, node_name, node_text, parse
from app.loaders.base import module_qname

HTTP_VERBS = {"get", "post", "put", "patch", "delete", "head", "options", "api_route", "route", "websocket"}
PY_BUILTINS = set(dir(__builtins__)) if isinstance(__builtins__, dict) is False else set(__builtins__.keys())
PY_BUILTINS |= {"print", "len", "str", "int", "dict", "list", "set", "tuple", "isinstance", "super", "range", "open",
                "getattr", "setattr", "hasattr", "enumerate", "zip", "sorted", "min", "max", "sum", "any", "all", "bool",
                "float", "type", "repr", "map", "filter", "iter", "next", "id", "hash", "format", "vars", "abs", "round"}


def _empty(module: str, language: str, level: str) -> dict[str, Any]:
    return {"module": module, "language": language, "analysis_level": level, "symbols": [], "imports": [], "calls": [],
            "refs": [], "inherits": [], "routes": [], "api_calls": [], "errors": []}


def analyze_file(text: str, path: str, language: str | None) -> dict[str, Any]:
    module = module_qname(path)
    if language == "python":
        try:
            return _PyAnalyzer(text, path, module).run()
        except SyntaxError as exc:
            res = _generic_symbols(text, path, "python", module)
            res["errors"].append(f"python ast: {exc.msg} at line {exc.lineno}")
            return res
    if language in ("javascript", "typescript", "tsx"):
        return _JsAnalyzer(text, path, module, language).run()
    if language in SPECS:
        return _generic_symbols(text, path, language, module)
    return _empty(module, language or "unknown", "none")


# ------------------------------------------------------------------ Python
def _dotted(node: ast.AST) -> str | None:
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    if isinstance(cur, ast.Call):
        inner = _dotted(cur.func)
        if inner:
            parts.append(inner + "()")
            return ".".join(reversed(parts))
    return None


class _PyAnalyzer:
    def __init__(self, text: str, path: str, module: str):
        self.text, self.path, self.module = text, path, module
        self.lines = text.split("\n")
        self.res = _empty(module, "python", "full")
        self.is_test_file = is_test_path(path)
        self.router_prefixes: dict[str, str] = {}

    def run(self) -> dict[str, Any]:
        tree = ast.parse(self.text)
        end = len(self.lines)
        self.res["symbols"].append({"qualified_name": self.module, "name": self.module.split(".")[-1],
                                    "symbol_type": "module", "start_line": 1, "end_line": max(1, end), "signature": None,
                                    "parent": None, "docstring": (ast.get_docstring(tree) or "")[:500] or None,
                                    "is_test": self.is_test_file, "meta": {}})
        self._collect_router_prefixes(tree)
        self._imports(tree)
        self._body(tree.body, self.module, None)
        return self.res

    def _collect_router_prefixes(self, tree: ast.Module) -> None:
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                fn = _dotted(node.value.func) or ""
                if fn.split(".")[-1] in ("APIRouter", "Blueprint", "Router"):
                    prefix = ""
                    for kw in node.value.keywords:
                        if kw.arg in ("prefix", "url_prefix") and isinstance(kw.value, ast.Constant):
                            prefix = str(kw.value.value)
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            self.router_prefixes[t.id] = prefix

    def _resolve_relative(self, level: int, mod: str | None) -> str:
        if level == 0:
            return mod or ""
        pkg_parts = self.module.split(".")
        is_pkg = self.path.endswith("__init__.py")
        base = pkg_parts if is_pkg else pkg_parts[:-1]
        if level > 1:
            base = base[: len(base) - (level - 1)]
        return ".".join([*base, mod] if mod else base)

    def _imports(self, tree: ast.Module) -> None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    local = a.asname or a.name.split(".")[0]
                    target = a.name if a.asname else a.name.split(".")[0]
                    self.res["imports"].append({"local": local, "target": target, "line": node.lineno, "kind": "module",
                                                "full": a.name})
            elif isinstance(node, ast.ImportFrom):
                base = self._resolve_relative(node.level, node.module)
                for a in node.names:
                    if a.name == "*":
                        continue
                    self.res["imports"].append({"local": a.asname or a.name, "target": f"{base}.{a.name}" if base else a.name,
                                                "line": node.lineno, "kind": "from", "full": base})

    def _signature(self, node: ast.AST) -> str:
        start = node.lineno
        body_start = node.body[0].lineno if getattr(node, "body", None) else start
        sig_lines = self.lines[start - 1: max(start, body_start - 1)]
        sig = " ".join(line.strip() for line in sig_lines)
        return sig[:400]

    def _body(self, body: list[ast.stmt], parent_q: str, parent_cls: str | None) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._function(node, parent_q, parent_cls)
            elif isinstance(node, ast.ClassDef):
                self._class(node, parent_q)

    def _start(self, node) -> int:
        decos = getattr(node, "decorator_list", [])
        return min([node.lineno] + [d.lineno for d in decos])

    def _class(self, node: ast.ClassDef, parent_q: str) -> None:
        q = f"{parent_q}.{node.name}"
        bases = [b for b in (_dotted(x) for x in node.bases) if b]
        is_model = any(b.split(".")[-1] in ("Base", "DeclarativeBase", "Model", "SQLModel", "Document") for b in bases) \
            or any(isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__tablename__" for t in s.targets)
                   for s in node.body)
        is_schema = any(b.split(".")[-1] in ("BaseModel", "Schema") for b in bases)
        self.res["symbols"].append({
            "qualified_name": q, "name": node.name, "symbol_type": "class", "start_line": self._start(node),
            "end_line": node.end_lineno or node.lineno, "signature": self._signature(node), "parent": parent_q,
            "docstring": (ast.get_docstring(node) or "")[:500] or None,
            "is_test": self.is_test_file and node.name.startswith("Test"),
            "meta": {"bases": bases, "is_model": is_model, "is_schema": is_schema}})
        for b in bases:
            self.res["inherits"].append({"cls": q, "base": b, "line": node.lineno})
        self._body(node.body, q, q)

    def _function(self, node, parent_q: str, parent_cls: str | None) -> None:
        q = f"{parent_q}.{node.name}"
        is_test = self.is_test_file and (node.name.startswith("test") or (parent_cls or "").split(".")[-1].startswith("Test"))
        self.res["symbols"].append({
            "qualified_name": q, "name": node.name, "symbol_type": "method" if parent_cls else "function",
            "start_line": self._start(node), "end_line": node.end_lineno or node.lineno,
            "signature": self._signature(node), "parent": parent_q,
            "docstring": (ast.get_docstring(node) or "")[:500] or None, "is_test": is_test,
            "meta": {"async": isinstance(node, ast.AsyncFunctionDef),
                     "decorators": [d for d in (_dotted(x.func if isinstance(x, ast.Call) else x) for x in node.decorator_list) if d]}})
        # routes from decorators: @router.post("/login")
        for d in node.decorator_list:
            if isinstance(d, ast.Call):
                fn = _dotted(d.func) or ""
                parts = fn.split(".")
                if len(parts) >= 2 and parts[-1] in HTTP_VERBS and d.args and isinstance(d.args[0], ast.Constant) \
                        and isinstance(d.args[0].value, str):
                    prefix = self.router_prefixes.get(parts[0], "")
                    method = parts[-1].upper()
                    if method in ("ROUTE", "API_ROUTE"):
                        method = "ANY"
                        for kw in d.keywords:
                            if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                                method = ",".join(str(e.value) for e in kw.value.elts if isinstance(e, ast.Constant))
                    self.res["routes"].append({"handler": q, "method": method, "path": prefix + d.args[0].value,
                                               "line": d.lineno, "router": parts[0]})
        # calls / references inside the body (excluding nested defs, which are their own symbols)
        seen_refs: set[tuple[str, int]] = set()
        for sub in self._walk_no_nested(node):
            if isinstance(sub, ast.Call):
                callee = _dotted(sub.func)
                if callee and callee.split(".")[0] not in PY_BUILTINS or (callee and "." in callee):
                    self.res["calls"].append({"caller": q, "callee": callee, "line": sub.lineno})
                # HTTP calls to API routes (test clients, requests/httpx): client.post("/api/auth/login")
                if callee and "." in callee and sub.args and isinstance(sub.args[0], (ast.Constant, ast.JoinedStr)):
                    verb = callee.rsplit(".", 1)[-1].lower()
                    obj = callee.rsplit(".", 1)[0].split(".")[-1].lower()
                    first = sub.args[0]
                    path = first.value if isinstance(first, ast.Constant) else "".join(
                        v.value if isinstance(v, ast.Constant) else "{}" for v in first.values)
                    if verb in HTTP_VERBS and isinstance(path, str) and path.startswith("/") and \
                            obj in ("client", "test_client", "requests", "httpx", "session", "api", "http", "app"):
                        self.res["api_calls"].append({"caller": q, "method": verb.upper(), "path": path.split("?")[0],
                                                      "line": sub.lineno})
                # FastAPI dependency injection: Depends(get_current_user)
                if callee and callee.split(".")[-1] in ("Depends", "Security"):
                    for a in sub.args:
                        dn = _dotted(a)
                        if dn:
                            self.res["refs"].append({"caller": q, "name": dn, "line": sub.lineno, "kind": "dependency"})
            elif isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                key = (sub.id, sub.lineno)
                if sub.id not in PY_BUILTINS and key not in seen_refs and sub.id[:1].isupper():
                    seen_refs.add(key)
                    self.res["refs"].append({"caller": q, "name": sub.id, "line": sub.lineno, "kind": "name"})
        # default-argument Depends(...) live in node.args.defaults which _walk_no_nested covers via args
        self._body(node.body, q, None)

    @staticmethod
    def _walk_no_nested(fn) -> list[ast.AST]:
        out = []
        stack = list(fn.args.defaults) + list(fn.args.kw_defaults or []) + list(fn.body)
        stack += [a.annotation for a in fn.args.args if a.annotation is not None]
        if fn.returns is not None:
            stack.append(fn.returns)
        stack = [s for s in stack if s is not None]
        while stack:
            n = stack.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                continue
            out.append(n)
            stack.extend(ast.iter_child_nodes(n))
        return out


# ------------------------------------------------------------------ JS / TS
_HTTP_CLIENT = re.compile(r"^(fetch|axios|api|http|client|request|apiClient|\w*Api|\w*Client)(\.(get|post|put|patch|delete|request))?$")


class _JsAnalyzer:
    def __init__(self, text: str, path: str, module: str, language: str):
        self.text, self.path, self.module, self.language = text, path, module, language
        self.spec = SPECS[language]
        self.res = _empty(module, language, "full")
        self.is_test_file = is_test_path(path)

    def run(self) -> dict[str, Any]:
        tree = parse(self.text, self.language)
        if tree is None:
            self.res["analysis_level"] = "none"
            return self.res
        lines = self.text.split("\n")
        self.res["symbols"].append({"qualified_name": self.module, "name": self.module.split(".")[-1], "symbol_type": "module",
                                    "start_line": 1, "end_line": max(1, len(lines)), "signature": None, "parent": None,
                                    "docstring": None, "is_test": self.is_test_file, "meta": {}})
        self._container(list(tree.root_node.named_children), self.module, None)
        self._imports(tree.root_node)
        self._scan_calls(tree.root_node, self.module)
        return self.res

    def _container(self, nodes: list[Node], parent_q: str, parent_cls: str | None) -> None:
        for n in nodes:
            item = classify_node(n, self.spec)
            if item.kind in ("function", "var_function", "class", "type") and item.name:
                q = f"{parent_q}.{item.name}"
                stype = {"function": "method" if parent_cls else "function", "var_function": "function",
                         "class": "class", "type": "type"}[item.kind]
                if item.kind == "var_function" and item.name[:1].isupper() and self.language in ("tsx", "javascript"):
                    stype = "component"
                sig = node_text(item.node).split("\n")[0][:300]
                self.res["symbols"].append({"qualified_name": q, "name": item.name, "symbol_type": stype,
                                            "start_line": item.outer.start_point[0] + 1, "end_line": item.outer.end_point[0] + 1,
                                            "signature": sig, "parent": parent_q, "docstring": None,
                                            "is_test": self.is_test_file, "meta": {}})
                if item.kind == "class":
                    for ch in item.node.named_children:
                        if ch.type == "class_heritage":
                            for ident in _descendants(ch, ("identifier", "type_identifier", "member_expression")):
                                self.res["inherits"].append({"cls": q, "base": node_text(ident), "line": ch.start_point[0] + 1})
                                break
                    self._container([c.outer for c in item.children], q, q)
            elif item.kind == "namespace":
                self._container(namespace_items(item.node, self.spec), f"{parent_q}.{item.name}" if item.name else parent_q, None)

    def _imports(self, root: Node) -> None:
        for n in root.named_children:
            node = n
            if node.type == "import_statement":
                src = node.child_by_field_name("source")
                if src is None:
                    continue
                target_mod = self._resolve_module(node_text(src).strip("'\"`"))
                line = node.start_point[0] + 1
                for d in _descendants(node, ("import_specifier", "namespace_import", "identifier")):
                    if d.type == "import_specifier":
                        name = node_text(d.child_by_field_name("name") or d)
                        alias = d.child_by_field_name("alias")
                        self.res["imports"].append({"local": node_text(alias) if alias else name, "target": f"{target_mod}.{name}",
                                                    "line": line, "kind": "named", "full": target_mod})
                    elif d.type == "namespace_import":
                        ident = next(iter(_descendants(d, ("identifier",))), None)
                        if ident is not None:
                            self.res["imports"].append({"local": node_text(ident), "target": target_mod, "line": line,
                                                        "kind": "module", "full": target_mod})
                    elif d.type == "identifier" and d.parent is not None and d.parent.type == "import_clause":
                        self.res["imports"].append({"local": node_text(d), "target": f"{target_mod}.default", "line": line,
                                                    "kind": "default", "full": target_mod})

    def _resolve_module(self, spec: str) -> str:
        if spec.startswith("."):
            base = self.path.rsplit("/", 1)[0] if "/" in self.path else ""
            parts = [p for p in base.split("/") if p]
            for seg in spec.split("/"):
                if seg == "..":
                    if parts:
                        parts.pop()
                elif seg and seg != ".":
                    parts.append(seg)
            return module_qname("/".join(parts) + ".ts").replace("/", ".")
        if spec.startswith("@/"):
            return module_qname("src/" + spec[2:] + ".ts")
        return spec  # external package

    def _enclosing(self, node: Node) -> str:
        names = []
        cur = node.parent
        while cur is not None:
            if cur.type in self.spec.wrappers:  # the wrapped definition is visited on its own
                cur = cur.parent
                continue
            item = classify_node(cur, self.spec)
            if item.kind in ("function", "var_function", "class") and item.name:
                names.append(item.name)
            cur = cur.parent
        return ".".join([self.module, *reversed(names)]) if names else self.module

    def _scan_calls(self, root: Node, module: str) -> None:
        stack = [root]
        while stack:
            n = stack.pop()
            stack.extend(n.named_children)
            if n.type != "call_expression":
                continue
            fn = n.child_by_field_name("function")
            if fn is None:
                continue
            callee = node_text(fn)
            if len(callee) > 120 or "\n" in callee:
                continue
            line = n.start_point[0] + 1
            caller = self._enclosing(n)
            self.res["calls"].append({"caller": caller, "callee": callee, "line": line})
            args = n.child_by_field_name("arguments")
            first = args.named_children[0] if args is not None and args.named_children else None
            first_str = node_text(first).strip("'\"`") if first is not None and first.type in ("string", "template_string") else None
            parts = callee.split(".")
            if first_str and first_str.startswith("/") and len(parts) == 2 and parts[1] in HTTP_VERBS \
                    and parts[0] in ("app", "router", "server", "api", "route"):
                if parts[0] in ("app", "router", "server", "route") and not _HTTP_CLIENT.match(callee):
                    self.res["routes"].append({"handler": caller, "method": parts[1].upper(), "path": first_str, "line": line,
                                               "router": parts[0]})
                    continue
            if first_str and (first_str.startswith("/") or first_str.startswith("http")) and _HTTP_CLIENT.match(callee):
                method = parts[1].upper() if len(parts) > 1 and parts[1] in HTTP_VERBS else "GET"
                self.res["api_calls"].append({"caller": caller, "method": method, "path": first_str.split("?")[0], "line": line})


def _descendants(node: Node, types: tuple[str, ...]):
    stack = [node]
    while stack:
        n = stack.pop(0)
        if n.type in types and n is not node:
            yield n
        stack.extend(n.named_children)


# ------------------------------------------------------------------ other languages
def _generic_symbols(text: str, path: str, language: str, module: str) -> dict[str, Any]:
    res = _empty(module, language, "symbols_only")
    spec = SPECS.get(language)
    tree = parse(text, language) if spec else None
    lines = text.split("\n")
    res["symbols"].append({"qualified_name": module, "name": module.split(".")[-1], "symbol_type": "module", "start_line": 1,
                           "end_line": max(1, len(lines)), "signature": None, "parent": None, "docstring": None,
                           "is_test": is_test_path(path), "meta": {}})
    if tree is None or spec is None:
        return res

    def walk(nodes: list[Node], parent_q: str, in_class: bool):
        for n in nodes:
            item = classify_node(n, spec)
            if item.kind in ("function", "class", "type", "var_function") and item.name:
                q = f"{parent_q}.{item.name}"
                res["symbols"].append({"qualified_name": q, "name": item.name,
                                       "symbol_type": {"function": "method" if in_class else "function", "class": "class",
                                                       "type": "type", "var_function": "function"}[item.kind],
                                       "start_line": item.outer.start_point[0] + 1, "end_line": item.outer.end_point[0] + 1,
                                       "signature": node_text(item.node).split("\n")[0][:300], "parent": parent_q,
                                       "docstring": None, "is_test": is_test_path(path), "meta": {}})
                if item.kind == "class":
                    walk([c.outer for c in item.children], q, True)
            elif item.kind == "namespace":
                nm = item.name or node_name(item.node)
                walk(namespace_items(item.node, spec), f"{parent_q}.{nm}" if nm else parent_q, item.node.type == "impl_item")

    walk(list(tree.root_node.named_children), module, False)
    return res
