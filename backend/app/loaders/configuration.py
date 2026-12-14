"""ConfigurationLoader: JSON / YAML / TOML / XML / SQL / Dockerfile / INI.

Files are validated with safe parsers only (json, yaml.safe_load, tomllib, defusedxml) and never
executed. Sensitive values are redacted line-preservingly before anything else sees them.
"""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

import yaml

from app.ingestion.secret_scanner import redact_text
from app.loaders.base import BaseLoader, LoadContext, LoadedDocument, new_document_id, normalize_newlines, read_text


def _validate(text: str, language: str | None) -> tuple[str, str | None]:
    try:
        if language == "json":
            json.loads(text)
        elif language == "yaml":
            list(yaml.safe_load_all(text))
        elif language == "toml":
            tomllib.loads(text)
        elif language == "xml":
            from defusedxml import ElementTree as DET

            DET.fromstring(text.encode("utf-8"))
        else:
            return "TEXT", None
        return "PARSED", None
    except Exception as exc:  # invalid file: still indexed, line-based
        return "PARSE_ERROR", f"{type(exc).__name__}: {str(exc)[:200]}"


class ConfigurationLoader(BaseLoader):
    def load(self, path: Path, rel_path: str, language: str | None, category: str, ctx: LoadContext) -> list[LoadedDocument]:
        content, findings = redact_text(normalize_newlines(read_text(path)))
        status, err = _validate(content, language)
        return [LoadedDocument(
            document_id=new_document_id(ctx.snapshot_id, rel_path), workspace_id=ctx.workspace_id,
            repository_id=ctx.repository_id, snapshot_id=ctx.snapshot_id, source_type=category, file_path=rel_path,
            language=language, content=content, start_line=1, end_line=content.count("\n") + 1, commit_sha=ctx.commit_sha,
            source_url=f"{ctx.source_url_base}/{rel_path}" if ctx.source_url_base else None,
            metadata={"secrets_redacted": len(findings), "parse_status": status, "parse_error": err})]
