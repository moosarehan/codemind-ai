"""MarkdownLoader: Markdown / reStructuredText / plain-text documentation.

Structure (headings, lists, tables, fenced code, links, sections) is preserved by keeping the
verbatim text with its line numbers; the heading-aware splitter in chunking/document_chunker.py
uses markdown-it-py's block line maps to cut at section boundaries.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.ingestion.secret_scanner import redact_text
from app.loaders.base import BaseLoader, LoadContext, LoadedDocument, new_document_id, normalize_newlines, read_text

_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


class MarkdownLoader(BaseLoader):
    def load(self, path: Path, rel_path: str, language: str | None, category: str, ctx: LoadContext) -> list[LoadedDocument]:
        content, findings = redact_text(normalize_newlines(read_text(path)))
        headings = [(i + 1, line.lstrip("#").strip()) for i, line in enumerate(content.split("\n"))
                    if re.match(r"^#{1,6}\s", line)]
        links = [m.group(2) for m in _LINK.finditer(content)][:200]
        return [LoadedDocument(
            document_id=new_document_id(ctx.snapshot_id, rel_path), workspace_id=ctx.workspace_id,
            repository_id=ctx.repository_id, snapshot_id=ctx.snapshot_id, source_type=category, file_path=rel_path,
            language=language or "markdown", content=content, start_line=1, end_line=content.count("\n") + 1,
            commit_sha=ctx.commit_sha, source_url=f"{ctx.source_url_base}/{rel_path}" if ctx.source_url_base else None,
            metadata={"secrets_redacted": len(findings), "headings": headings[:300], "links": links,
                      "parse_status": "MARKDOWN" if (language or "markdown") == "markdown" else "TEXT"})]
