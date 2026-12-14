"""Strategy A/B/C: syntax-aware source code chunking with Tree-sitter.

* A - one chunk per function / method / class / component / type definition / import group /
      significant module-level block, with the original line numbers.
* B - classes larger than the max chunk size become a verbatim parent "class header" chunk plus
      one child chunk per method (parent_chunk_key links them).
* C - functions larger than the max chunk size are split at nested statement boundaries; every
      segment shares the parent symbol, keeps its order and gets the signature in its context
      header (never in the verbatim content).
Small complete functions are never split to reach a target size.
"""
from __future__ import annotations

from dataclasses import dataclass

from tree_sitter import Node

from app.chunking.fallback_chunker import fallback_chunks, split_lines
from app.core.config import get_settings
from app.intelligence.parser import (
    SPECS,
    DefItem,
    LangSpec,
    class_body,
    classify_node,
    count_errors,
    error_coverage,
    namespace_items,
    node_text,
    parse,
)
from app.loaders.base import ChunkDraft, estimate_tokens, module_qname


@dataclass
class ChunkResult:
    chunks: list[ChunkDraft]
    parse_status: str  # AST_OK | AST_PARTIAL | FALLBACK
    parse_error: str | None = None


def _signature(node: Node, text_lines: list[str]) -> str:
    """First line(s) of a definition up to the body - used only for context headers."""
    body = node.child_by_field_name("body")
    start = node.start_point[0]
    end = body.start_point[0] if body is not None else start
    end = min(end, start + 4)
    sig = "\n".join(text_lines[start:end + 1]).strip()
    if body is not None and body.start_point[0] == start:
        sig = text_lines[start][: body.start_point[1]].strip()
    return sig[:400]


class AstChunker:
    def __init__(self):
        s = get_settings()
        self.target = s.code_chunk_target_tokens
        self.max = s.code_chunk_max_tokens
        self.overlap = s.code_chunk_overlap_tokens

    def chunk(self, text: str, path: str, language: str, source_type: str) -> ChunkResult:
        spec = SPECS.get(language)
        tree = parse(text, language) if spec else None
        if spec is None or tree is None:
            reason = "no_grammar" if spec is None else "parse_failed"
            return ChunkResult(fallback_chunks(text, path, language, source_type, reason), "FALLBACK", reason)
        root = tree.root_node
        errors = count_errors(root)
        status = "AST_OK" if errors == 0 else "AST_PARTIAL"
        coverage = error_coverage(root) if errors else 0.0
        if errors and (errors >= 20 or coverage > 0.3):
            return ChunkResult(fallback_chunks(text, path, language, source_type, "syntax_errors"), "FALLBACK",
                               f"{errors} syntax error node(s) covering {coverage:.0%} of the file")
        self.lines = text.split("\n")
        self.path, self.language, self.source_type, self.spec = path, language, source_type, spec
        self.module = module_qname(path)
        self.out: list[ChunkDraft] = []
        self.import_lines: list[str] = []
        self._walk_container(list(root.named_children), parent_q=self.module, parent_key=None, parent_sig=None)
        if not self.out:
            return ChunkResult(fallback_chunks(text, path, language, source_type, "no_definitions"), status,
                               None if errors == 0 else f"{errors} syntax error(s)")
        if self.import_lines:
            imp = "\n".join(self.import_lines[:12])
            for c in self.out:
                if c.chunk_kind != "imports":
                    c.context_header += f"\nImports:\n{imp}"
        return ChunkResult(self.out, status, None if errors == 0 else f"{errors} syntax error(s) (partial AST)")

    # ------------------------------------------------------------------ helpers
    def _range_text(self, a: int, b: int) -> str:
        return "\n".join(self.lines[a - 1:b])

    def _header(self, qname: str | None, kind: str, signature: str | None = None, parent_sig: str | None = None,
                extra: str = "") -> str:
        h = [f"File: {self.path}", f"Language: {self.language}"]
        if qname:
            h.append(f"Symbol: {qname} ({kind})")
        if signature:
            h.append(f"Signature: {signature}")
        if parent_sig:
            h.append(f"Parent: {parent_sig}")
        if extra:
            h.append(extra)
        return "\n".join(h)

    def _emit(self, kind: str, a: int, b: int, name: str | None, qname: str | None, header: str,
              parent_q: str | None = None, parent_key: str | None = None, segment: int | None = None,
              meta: dict | None = None) -> ChunkDraft:
        content = self._range_text(a, b)
        key = f"{kind}:{qname or ''}:{a}-{b}"
        c = ChunkDraft(source_type=self.source_type, chunk_kind=kind, content=content, file_path=self.path,
                       language=self.language, context_header=header, start_line=a, end_line=b, symbol_name=name,
                       qualified_symbol_name=qname, parent_symbol_key=parent_q, parent_chunk_key=parent_key,
                       local_key=key, segment_index=segment, metadata=meta or {})
        self.out.append(c)
        return c

    @staticmethod
    def _lines(node: Node) -> tuple[int, int]:
        a, b = node.start_point[0] + 1, node.end_point[0] + 1
        if node.end_point[1] == 0 and b > a:
            b -= 1
        return a, b

    def _leading_comment_start(self, nodes: list[Node], idx: int, start: int) -> int:
        """Attach contiguous comments directly above a definition to it."""
        j = idx - 1
        while j >= 0 and nodes[j].type in self.spec.comment and nodes[j].end_point[0] + 1 >= start - 1:
            start = nodes[j].start_point[0] + 1
            j -= 1
        return start

    # ------------------------------------------------------------------ traversal
    def _walk_container(self, nodes: list[Node], parent_q: str, parent_key: str | None, parent_sig: str | None) -> None:
        pending: list[Node] = []
        import_group: list[Node] = []
        consumed_comments: set[int] = set()

        def flush_pending():
            if not pending:
                return
            a = self._lines(pending[0])[0]
            b = self._lines(pending[-1])[1]
            text = self._range_text(a, b)
            if not text.strip():
                pending.clear()
                return
            # Skip trivially small module noise (single short line), but keep meaningful module code.
            meaningful = [n for n in pending if n.type not in self.spec.comment]
            if not meaningful and estimate_tokens(text) < 40:
                pending.clear()
                return
            for i, (x, y) in enumerate(split_lines("\n".join(self.lines), a, b, self.target, self.max, self.overlap)):
                self._emit("module_code", x, y, None, parent_q,
                           self._header(parent_q, "module code"), parent_q=parent_q, parent_key=parent_key,
                           segment=i)
            pending.clear()

        def flush_imports():
            if not import_group:
                return
            a = self._lines(import_group[0])[0]
            b = self._lines(import_group[-1])[1]
            self.import_lines.extend(self._range_text(a, b).split("\n"))
            self._emit("imports", a, b, None, parent_q, self._header(parent_q, "imports"), parent_q=parent_q,
                       parent_key=parent_key)
            import_group.clear()

        for idx, node in enumerate(nodes):
            item = classify_node(node, self.spec)
            if node.type in self.spec.comment:
                # Will be attached to the next definition if adjacent, else treated as module code.
                nxt = nodes[idx + 1] if idx + 1 < len(nodes) else None
                if nxt is not None and classify_node(nxt, self.spec).kind in ("function", "class", "type", "var_function") \
                        and nxt.start_point[0] - node.end_point[0] <= 1:
                    consumed_comments.add(idx)
                    continue
                pending.append(node)
                continue
            if item.kind == "import":
                flush_pending()
                import_group.append(node)
                continue
            flush_imports()
            if item.kind in ("function", "var_function", "class", "type"):
                flush_pending()
                start = self._leading_comment_start(nodes, idx, self._lines(item.outer)[0])
                self._definition(item, start, parent_q, parent_key, parent_sig)
            elif item.kind == "namespace":
                flush_pending()
                nsq = f"{parent_q}.{item.name}" if item.name else parent_q
                self._walk_container(namespace_items(item.node, self.spec), nsq, parent_key, parent_sig)
            else:
                pending.append(node)
                if sum(estimate_tokens(node_text(n)) for n in pending) > self.max:
                    flush_pending()
        flush_imports()
        flush_pending()

    def _definition(self, item: DefItem, start: int, parent_q: str, parent_key: str | None, parent_sig: str | None) -> None:
        a, b = start, self._lines(item.outer)[1]
        name = item.name or "<anonymous>"
        qname = f"{parent_q}.{name}"
        sig = _signature(item.node, self.lines)
        tokens = estimate_tokens(self._range_text(a, b))
        if item.kind == "class":
            if tokens <= self.max or not item.children:
                if tokens > self.max:  # class without methods but huge: split by lines
                    for i, (x, y) in enumerate(split_lines("\n".join(self.lines), a, b, self.target, self.max, self.overlap)):
                        self._emit("class_segment", x, y, name, qname, self._header(qname, "class segment", sig, parent_sig),
                                   parent_q=parent_q, parent_key=parent_key, segment=i)
                    return
                self._emit("class", a, b, name, qname, self._header(qname, "class", sig, parent_sig),
                           parent_q=parent_q, parent_key=parent_key)
                return
            # Strategy B: verbatim class header (up to the first member) as the bounded parent.
            first_member = min(self._lines(ch.outer)[0] for ch in item.children)
            header_end = max(a, first_member - 1)
            member_sigs = [_signature(ch.node, self.lines).split("\n")[0][:160] for ch in item.children][:40]
            ctx = self._header(qname, "class", sig, parent_sig, "Members:\n  " + "\n  ".join(member_sigs))
            header_end_bounded = header_end
            while estimate_tokens(self._range_text(a, header_end_bounded)) > self.max and header_end_bounded > a:
                header_end_bounded -= max(1, (header_end_bounded - a) // 4)
            parent_chunk = self._emit("class_header", a, header_end_bounded, name, qname, ctx, parent_q=parent_q,
                                      parent_key=parent_key, meta={"member_count": len(item.children)})
            body = class_body(item.node)
            members = list(body.named_children) if body is not None else []
            # Non-method statements inside the class body after the header are grouped as class code.
            self._walk_container(members, qname, parent_chunk.local_key, sig.split("\n")[0])
            # Remove duplicate coverage of lines already in the header.
            self.out = [c for c in self.out if not (c.chunk_kind == "module_code" and c.parent_chunk_key == parent_chunk.local_key
                                                     and c.end_line is not None and c.end_line <= header_end_bounded)]
            return
        kind = {"function": "method" if parent_sig else "function", "var_function": "function", "type": "type"}[item.kind]
        if tokens <= self.max:
            self._emit(kind, a, b, name, qname, self._header(qname, kind, sig, parent_sig), parent_q=parent_q,
                       parent_key=parent_key)
            return
        self._split_oversized(item, a, b, name, qname, kind, sig, parent_q, parent_key, parent_sig)

    def _split_oversized(self, item: DefItem, a: int, b: int, name: str, qname: str, kind: str, sig: str,
                         parent_q: str, parent_key: str | None, parent_sig: str | None) -> None:
        """Strategy C: split at statement boundaries of the body; fall back to line splits."""
        body = item.node.child_by_field_name("body")
        stmts = list(body.named_children) if body is not None else []
        boundaries: list[tuple[int, int]] = []
        if stmts:
            seg_start = a
            seg_end = None
            seg_tokens = 0
            for st in stmts:
                sa, sb = self._lines(st)
                st_tokens = estimate_tokens(self._range_text(sa, sb))
                if seg_end is not None and seg_tokens + st_tokens > self.target:
                    boundaries.append((seg_start, seg_end))
                    seg_start, seg_tokens = sa, 0
                seg_end = sb
                seg_tokens = estimate_tokens(self._range_text(seg_start, seg_end))
            boundaries.append((seg_start, b))
        else:
            boundaries = [(a, b)]
        final: list[tuple[int, int]] = []
        for x, y in boundaries:
            if estimate_tokens(self._range_text(x, y)) > self.max:
                final.extend(split_lines("\n".join(self.lines), x, y, self.target, self.max, self.overlap))
            else:
                final.append((x, y))
        total = len(final)
        for i, (x, y) in enumerate(final):
            # minimal overlap: repeat the previous segment's last line in the context header only
            prev_tail = self.lines[final[i - 1][1] - 1].strip()[:200] if i > 0 else ""
            extra = f"Segment {i + 1} of {total} of {qname}" + (f"\nPrevious line: {prev_tail}" if prev_tail else "")
            self._emit(f"{kind}_segment", x, y, name, qname, self._header(qname, kind, sig, parent_sig, extra),
                       parent_q=parent_q, parent_key=parent_key, segment=i,
                       meta={"segment_count": total, "parent_symbol": qname})
