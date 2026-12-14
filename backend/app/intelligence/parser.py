"""Tree-sitter parsing layer shared by the AST chunker and the symbol extractor."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from tree_sitter import Node, Parser, Tree

from app.core.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class LangSpec:
    functions: frozenset[str]
    classes: frozenset[str]  # class-like containers whose body holds methods
    types: frozenset[str] = frozenset()  # interfaces / type aliases / enums (leaf definitions)
    wrappers: frozenset[str] = frozenset()  # decorated_definition / export_statement
    imports: frozenset[str] = frozenset()
    var_decls: frozenset[str] = frozenset()  # const X = () => ... (JS components)
    namespaces: frozenset[str] = frozenset()  # containers that hold top-level defs (namespace, impl)
    comment: frozenset[str] = frozenset({"comment", "line_comment", "block_comment"})
    full_support: bool = False  # dependency analysis available


F = frozenset
_JS_FUNCS = F({"function_declaration", "generator_function_declaration", "method_definition", "function_signature"})
_JS = LangSpec(functions=_JS_FUNCS, classes=F({"class_declaration", "abstract_class_declaration", "class"}),
               types=F({"interface_declaration", "type_alias_declaration", "enum_declaration"}),
               wrappers=F({"export_statement"}), imports=F({"import_statement"}),
               var_decls=F({"lexical_declaration", "variable_declaration"}),
               namespaces=F({"internal_module", "module"}), full_support=True)

SPECS: dict[str, LangSpec] = {
    "python": LangSpec(functions=F({"function_definition"}), classes=F({"class_definition"}),
                       wrappers=F({"decorated_definition"}),
                       imports=F({"import_statement", "import_from_statement", "future_import_statement"}),
                       full_support=True),
    "javascript": _JS, "typescript": _JS, "tsx": _JS,
    "java": LangSpec(functions=F({"method_declaration", "constructor_declaration"}),
                     classes=F({"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}),
                     imports=F({"import_declaration"}), namespaces=F()),
    "c": LangSpec(functions=F({"function_definition"}), classes=F(), types=F({"struct_specifier", "type_definition", "enum_specifier"}),
                  imports=F({"preproc_include"})),
    "cpp": LangSpec(functions=F({"function_definition"}), classes=F({"class_specifier", "struct_specifier"}),
                    types=F({"enum_specifier", "type_definition", "alias_declaration"}), wrappers=F({"template_declaration"}),
                    imports=F({"preproc_include"}), namespaces=F({"namespace_definition"})),
    "csharp": LangSpec(functions=F({"method_declaration", "constructor_declaration", "local_function_statement"}),
                       classes=F({"class_declaration", "interface_declaration", "struct_declaration", "record_declaration"}),
                       types=F({"enum_declaration", "delegate_declaration"}), imports=F({"using_directive"}),
                       namespaces=F({"namespace_declaration", "file_scoped_namespace_declaration"})),
    "kotlin": LangSpec(functions=F({"function_declaration"}), classes=F({"class_declaration", "object_declaration"}),
                       imports=F({"import_header", "import_list"})),
    "go": LangSpec(functions=F({"function_declaration", "method_declaration"}), classes=F(),
                   types=F({"type_declaration"}), imports=F({"import_declaration"})),
    "rust": LangSpec(functions=F({"function_item"}), classes=F({"trait_item"}),
                     types=F({"struct_item", "enum_item", "type_item"}), imports=F({"use_declaration"}),
                     namespaces=F({"impl_item", "mod_item"})),
    "ruby": LangSpec(functions=F({"method", "singleton_method"}), classes=F({"class", "module"})),
    "php": LangSpec(functions=F({"function_definition", "method_declaration"}),
                    classes=F({"class_declaration", "interface_declaration", "trait_declaration"}),
                    imports=F({"namespace_use_declaration"})),
}

NAME_TYPES = ("identifier", "type_identifier", "simple_identifier", "property_identifier", "field_identifier", "constant", "name")


@lru_cache(maxsize=32)
def _parser(lang: str) -> Parser | None:
    try:
        import tree_sitter_language_pack as tslp

        return Parser(tslp.get_language(lang))
    except Exception as exc:  # grammar unavailable
        log.warning("No tree-sitter grammar for %s: %s", lang, exc)
        return None


def parse(text: str, lang: str) -> Tree | None:
    p = _parser(lang)
    if p is None:
        return None
    try:
        return p.parse(text.encode("utf-8"))
    except Exception as exc:  # pragma: no cover - parser crash
        log.warning("tree-sitter parse failed for %s: %s", lang, exc)
        return None


def has_grammar(lang: str | None) -> bool:
    return bool(lang) and _parser(lang) is not None


def node_text(node: Node) -> str:
    return node.text.decode("utf-8", errors="replace") if node.text is not None else ""


def node_name(node: Node) -> str | None:
    n = node.child_by_field_name("name")
    if n is not None:
        return node_text(n)
    decl = node.child_by_field_name("declarator")
    depth = 0
    while decl is not None and depth < 6:  # C/C++ function declarators
        inner = decl.child_by_field_name("declarator")
        if inner is None:
            if decl.type in NAME_TYPES or decl.type in ("qualified_identifier", "destructor_name", "operator_name"):
                return node_text(decl)
            break
        decl = inner
        depth += 1
    for child in node.children:
        if child.type in NAME_TYPES:
            return node_text(child)
    return None


def error_coverage(root: Node) -> float:
    """Fraction of the source bytes covered by ERROR nodes (tree-sitter merges many errors into few nodes)."""
    total = max(1, root.end_byte - root.start_byte)
    covered = 0
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type == "ERROR":
            covered += n.end_byte - n.start_byte
            continue
        stack.extend(n.children)
    return covered / total


def count_errors(node: Node, limit: int = 50) -> int:
    count = 0
    stack = [node]
    while stack and count < limit:
        n = stack.pop()
        if n.type == "ERROR" or n.is_missing:
            count += 1
        stack.extend(n.children)
    return count


@dataclass
class DefItem:
    kind: str  # import | function | class | type | var_function | other
    node: Node  # inner definition node
    outer: Node  # outer node (including decorators / export)
    name: str | None = None
    children: list["DefItem"] = field(default_factory=list)


def unwrap(node: Node, spec: LangSpec) -> Node:
    cur = node
    for _ in range(3):
        if cur.type in spec.wrappers:
            inner = cur.child_by_field_name("definition") or cur.child_by_field_name("declaration")
            if inner is None:
                named = [c for c in cur.named_children if c.type not in spec.comment and c.type != "decorator"]
                inner = named[-1] if named else None
            if inner is None:
                return cur
            cur = inner
        else:
            break
    return cur


def _var_function_name(node: Node) -> str | None:
    """`const Foo = () => {}` / `const foo = function() {}` -> 'Foo'."""
    for decl in node.named_children:
        if decl.type == "variable_declarator":
            value = decl.child_by_field_name("value")
            if value is not None and value.type in ("arrow_function", "function_expression", "function", "class",
                                                    "call_expression"):
                if value.type == "call_expression":
                    # React.memo(() => ...) / forwardRef(...) style components
                    args = value.child_by_field_name("arguments")
                    if not args or not any(a.type in ("arrow_function", "function_expression") for a in args.named_children):
                        continue
                name = decl.child_by_field_name("name")
                if name is not None and name.type == "identifier":
                    return node_text(name)
    return None


def classify_node(node: Node, spec: LangSpec) -> DefItem:
    inner = unwrap(node, spec)
    t = inner.type
    if node.type in spec.imports or t in spec.imports:
        return DefItem("import", inner, node)
    if t in spec.functions:
        return DefItem("function", inner, node, node_name(inner))
    if t in spec.classes:
        item = DefItem("class", inner, node, node_name(inner))
        item.children = class_members(inner, spec)
        return item
    if t in spec.types:
        return DefItem("type", inner, node, node_name(inner))
    if t in spec.var_decls:
        nm = _var_function_name(inner)
        if nm:
            return DefItem("var_function", inner, node, nm)
    if t in spec.namespaces:
        return DefItem("namespace", inner, node, node_name(inner))
    return DefItem("other", inner, node)


def class_body(node: Node) -> Node | None:
    body = node.child_by_field_name("body")
    if body is not None:
        return body
    for c in node.named_children:
        if c.type in ("class_body", "declaration_list", "field_declaration_list", "enum_body", "interface_body",
                      "block", "body_statement"):
            return c
    return None


def class_members(cls: Node, spec: LangSpec) -> list[DefItem]:
    body = class_body(cls)
    if body is None:
        return []
    out = []
    for child in body.named_children:
        item = classify_node(child, spec)
        if item.kind in ("function", "class", "var_function"):
            out.append(item)
    return out


def namespace_items(ns: Node, spec: LangSpec) -> list[Node]:
    body = ns.child_by_field_name("body") or class_body(ns)
    return list(body.named_children) if body is not None else []
