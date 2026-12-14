"""Strategy D: heading-aware documentation splitting.

Markdown is parsed with markdown-it-py (which reports source line maps), split at headings with
the full heading path preserved, keeping fenced code blocks and tables intact; oversized sections
are split at block boundaries and only line-split as a last resort. Docling output (PDF/DOCX) is
chunked by the PDF/Office loader using Docling's HybridChunker and only converted here.
"""
from __future__ import annotations

from dataclasses import dataclass

from markdown_it import MarkdownIt

from app.chunking.fallback_chunker import split_lines
from app.core.config import get_settings
from app.loaders.base import ChunkDraft, estimate_tokens


@dataclass
class _Block:
    start: int  # 1-based inclusive
    end: int
    kind: str
    heading_level: int = 0
    heading_text: str = ""


def _md_blocks(text: str) -> list[_Block]:
    md = MarkdownIt("commonmark").enable("table")
    tokens = md.parse(text)
    blocks: list[_Block] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.level == 0 and tok.map is not None and (tok.nesting in (0, 1)):
            a, b = tok.map[0] + 1, tok.map[1]
            if tok.type == "heading_open":
                inline = tokens[i + 1].content if i + 1 < len(tokens) else ""
                blocks.append(_Block(a, b, "heading", int(tok.tag[1]), inline.strip()))
            else:
                kind = {"fence": "code", "code_block": "code", "table_open": "table", "bullet_list_open": "list",
                        "ordered_list_open": "list", "blockquote_open": "quote", "paragraph_open": "paragraph",
                        "html_block": "html", "hr": "hr"}.get(tok.type, tok.type)
                blocks.append(_Block(a, max(a, b), kind))
        i += 1
    return blocks


def markdown_chunks(text: str, path: str, source_type: str, language: str = "markdown") -> list[ChunkDraft]:
    s = get_settings()
    target, overlap = s.doc_chunk_target_tokens, s.doc_chunk_overlap_tokens
    max_tokens = int(target * 1.6)
    lines = text.split("\n")
    blocks = _md_blocks(text)
    if not blocks:
        return _plain(text, path, source_type, language)

    def rtext(a: int, b: int) -> str:
        return "\n".join(lines[a - 1:b])

    # Build sections: (heading_path, [blocks])
    sections: list[tuple[list[str], list[_Block]]] = []
    path_stack: list[tuple[int, str]] = []
    current: list[_Block] = []
    current_path: list[str] = []
    for blk in blocks:
        if blk.kind == "heading":
            if current:
                sections.append((current_path, current))
            while path_stack and path_stack[-1][0] >= blk.heading_level:
                path_stack.pop()
            path_stack.append((blk.heading_level, blk.heading_text))
            current_path = [h for _, h in path_stack]
            current = [blk]
        else:
            current.append(blk)
    if current:
        sections.append((current_path, current))

    # Merge tiny consecutive sections that share a parent, up to the target size.
    merged: list[tuple[list[str], list[_Block]]] = []
    for hp, blks in sections:
        if merged:
            php, pblks = merged[-1]
            prev_tokens = estimate_tokens(rtext(pblks[0].start, pblks[-1].end))
            cur_tokens = estimate_tokens(rtext(blks[0].start, blks[-1].end))
            if prev_tokens < 120 and prev_tokens + cur_tokens <= target and hp[:-1] == php[:len(hp) - 1]:
                merged[-1] = (php if len(php) <= len(hp) else hp, pblks + blks)
                continue
        merged.append((hp, blks))

    out: list[ChunkDraft] = []
    for hp, blks in merged:
        heading = " > ".join(hp) if hp else "(preamble)"
        groups: list[list[_Block]] = [[]]
        tok = 0
        for blk in blks:
            bt = estimate_tokens(rtext(blk.start, blk.end))
            if groups[-1] and tok + bt > max_tokens:
                groups.append([])
                tok = 0
            groups[-1].append(blk)
            tok += bt
        for gi, grp in enumerate(groups):
            if not grp:
                continue
            a, b = grp[0].start, grp[-1].end
            # Overlap: start a continuation group at the previous group's last small block.
            if gi > 0 and groups[gi - 1]:
                prev = groups[gi - 1][-1]
                if estimate_tokens(rtext(prev.start, prev.end)) <= overlap and prev.kind not in ("code", "table"):
                    a = prev.start
            ranges = [(a, b)]
            if estimate_tokens(rtext(a, b)) > max_tokens:  # a single huge block (e.g. giant code fence)
                ranges = split_lines(text, a, b, target, max_tokens, overlap)
            for ri, (x, y) in enumerate(ranges):
                content = rtext(x, y)
                if not content.strip():
                    continue
                out.append(ChunkDraft(
                    source_type=source_type, chunk_kind="doc_section", content=content, file_path=path, language=language,
                    context_header=f"Document: {path}\nSection: {heading}", start_line=x, end_line=y,
                    symbol_name=hp[-1] if hp else None, qualified_symbol_name=heading, segment_index=gi * 100 + ri,
                    metadata={"heading_path": hp, "block_kinds": sorted({g.kind for g in grp})},
                ))
    return out


def _plain(text: str, path: str, source_type: str, language: str | None) -> list[ChunkDraft]:
    s = get_settings()
    lines = text.split("\n")
    out = []
    for i, (a, b) in enumerate(split_lines(text, 1, len(lines), s.doc_chunk_target_tokens,
                                           int(s.doc_chunk_target_tokens * 1.6), s.doc_chunk_overlap_tokens)):
        content = "\n".join(lines[a - 1:b])
        if content.strip():
            out.append(ChunkDraft(source_type=source_type, chunk_kind="doc_text", content=content, file_path=path,
                                  language=language, context_header=f"Document: {path}", start_line=a, end_line=b,
                                  segment_index=i))
    return out


def text_chunks(text: str, path: str, source_type: str, language: str | None) -> list[ChunkDraft]:
    return _plain(text, path, source_type, language)


def docling_chunks_to_drafts(items: list[dict], path: str, source_type: str, language: str) -> list[ChunkDraft]:
    """Convert pre-chunked Docling HybridChunker output (see loaders/pdf.py) into drafts."""
    out = []
    for i, it in enumerate(items):
        headings = it.get("headings") or []
        pages = it.get("pages") or []
        out.append(ChunkDraft(
            source_type=source_type, chunk_kind="doc_section", content=it["text"], file_path=path, language=language,
            context_header=f"Document: {path}\nSection: {' > '.join(headings) or '(body)'}"
                           + (f"\nPage: {pages[0]}" if pages else ""),
            page_number=pages[0] if pages else None, symbol_name=headings[-1] if headings else None,
            qualified_symbol_name=" > ".join(headings) or None, segment_index=i,
            metadata={"heading_path": headings, "pages": pages, "docling": True},
        ))
    return out
