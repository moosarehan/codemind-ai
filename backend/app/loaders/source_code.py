"""SourceCodeLoader: safe read + secret redaction + Tree-sitter/ast analysis of source files."""
from __future__ import annotations

from pathlib import Path

from app.ingestion.secret_scanner import redact_text
from app.intelligence.parser import count_errors, has_grammar, parse
from app.intelligence.symbols import analyze_file
from app.loaders.base import BaseLoader, LoadContext, LoadedDocument, new_document_id, normalize_newlines, read_text


class SourceCodeLoader(BaseLoader):
    def load(self, path: Path, rel_path: str, language: str | None, category: str, ctx: LoadContext) -> list[LoadedDocument]:
        raw = normalize_newlines(read_text(path))
        content, findings = redact_text(raw)
        meta: dict = {"secrets_redacted": len(findings), "parse_status": None, "parse_error": None}
        if language and has_grammar(language):
            tree = parse(content, language)
            if tree is None:
                meta.update(parse_status="PARSE_ERROR", parse_error="tree-sitter failed to parse the file")
            else:
                errs = count_errors(tree.root_node)
                meta["parse_status"] = "AST_OK" if errs == 0 else "AST_PARTIAL"
                if errs:
                    meta["parse_error"] = f"{errs}{'+' if errs >= 50 else ''} syntax error node(s)"
        else:
            meta["parse_status"] = "NO_GRAMMAR"
        analysis = analyze_file(content, rel_path, language)
        if analysis.get("errors"):
            meta["parse_error"] = "; ".join(filter(None, [meta.get("parse_error"), *analysis["errors"]]))
        meta["analysis"] = analysis
        lines = content.count("\n") + 1
        return [LoadedDocument(
            document_id=new_document_id(ctx.snapshot_id, rel_path), workspace_id=ctx.workspace_id,
            repository_id=ctx.repository_id, snapshot_id=ctx.snapshot_id, source_type=category, file_path=rel_path,
            language=language, content=content, start_line=1, end_line=lines, commit_sha=ctx.commit_sha,
            source_url=f"{ctx.source_url_base}/{rel_path}" if ctx.source_url_base else None, metadata=meta)]
