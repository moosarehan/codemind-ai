"""Strategy E: structure-aware configuration splitting.

JSON objects / YAML sections / TOML tables / SQL statements / Dockerfile stages / OpenAPI
operations each become chunks that retain hierarchical key paths and original line ranges.
Configuration files are parsed with safe parsers only and never executed.
"""
from __future__ import annotations

import json
import re

import yaml

from app.chunking.fallback_chunker import split_lines
from app.core.config import get_settings
from app.loaders.base import ChunkDraft, estimate_tokens

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def _lines(text: str) -> list[str]:
    return text.split("\n")


def _mk(kind: str, text: str, a: int, b: int, path: str, lang: str, source_type: str, key_path: str | None,
        meta: dict | None = None) -> ChunkDraft:
    lines = _lines(text)
    return ChunkDraft(source_type=source_type, chunk_kind=kind, content="\n".join(lines[a - 1:b]), file_path=path,
                      language=lang, context_header=f"File: {path}\nFormat: {lang}" + (f"\nKey path: {key_path}" if key_path else ""),
                      start_line=a, end_line=b, symbol_name=key_path.split(".")[-1] if key_path else None,
                      qualified_symbol_name=key_path, metadata=meta or {})


def _bounded(ranges: list[tuple[int, int, str | None, dict]], text: str, path: str, lang: str, source_type: str,
             kind: str) -> list[ChunkDraft]:
    s = get_settings()
    out: list[ChunkDraft] = []
    # merge tiny neighbouring sections so each chunk carries enough context
    merged: list[list] = []
    for a, b, key, meta in ranges:
        tok = estimate_tokens("\n".join(_lines(text)[a - 1:b]))
        if merged and merged[-1][4] + tok <= s.doc_chunk_target_tokens // 2 and merged[-1][1] + 1 >= a - 1:
            merged[-1][1] = b
            merged[-1][2] = f"{merged[-1][2]}, {key}" if key else merged[-1][2]
            merged[-1][4] += tok
        else:
            merged.append([a, b, key, meta, tok])
    for a, b, key, meta, tok in merged:
        if tok > s.code_chunk_max_tokens:
            for i, (x, y) in enumerate(split_lines(text, a, b, s.code_chunk_target_tokens, s.code_chunk_max_tokens,
                                                   s.code_chunk_overlap_tokens)):
                c = _mk(kind, text, x, y, path, lang, source_type, key, meta)
                c.segment_index = i
                out.append(c)
        else:
            out.append(_mk(kind, text, a, b, path, lang, source_type, key, meta))
    return out


# ------------------------------------------------------------------ JSON
def _json_top_level_keys(text: str) -> list[tuple[str, int, int]]:
    """Scan a JSON object and return (key, start_offset, end_offset) for top-level members."""
    i, n, depth = 0, len(text), 0
    in_str = esc = False
    members: list[tuple[str, int, int]] = []
    key_start = None
    cur_key = None
    str_start = 0
    while i < n:
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
                if depth == 1 and cur_key is None and key_start is None:
                    pass
                if depth == 1 and key_start is None:
                    candidate = text[str_start + 1:i]
                    j = i + 1
                    while j < n and text[j] in " \t\r\n":
                        j += 1
                    if j < n and text[j] == ":":
                        cur_key, key_start = candidate, str_start
        else:
            if ch == '"':
                in_str, str_start = True, i
            elif ch in "{[":
                depth += 1
            elif ch in "}]":
                if depth == 1 and key_start is not None:
                    members.append((cur_key, key_start, i))
                    key_start, cur_key = None, None
                depth -= 1
            elif ch == "," and depth == 1 and key_start is not None:
                members.append((cur_key, key_start, i))
                key_start, cur_key = None, None
        i += 1
    return members


def _offset_to_line(text: str, off: int) -> int:
    return text.count("\n", 0, off) + 1


def json_chunks(text: str, path: str, source_type: str) -> list[ChunkDraft]:
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return _generic(text, path, "json", source_type)
    if isinstance(data, dict) and ("openapi" in data or "swagger" in data):
        return openapi_chunks(text, data, path, "json", source_type)
    if not isinstance(data, dict):
        return _generic(text, path, "json", source_type)
    ranges = []
    for key, a, b in _json_top_level_keys(text):
        ranges.append((_offset_to_line(text, a), _offset_to_line(text, b), key, {}))
    if not ranges:
        return _generic(text, path, "json", source_type)
    return _bounded(ranges, text, path, "json", source_type, "config_section")


# ------------------------------------------------------------------ YAML
def yaml_chunks(text: str, path: str, source_type: str) -> list[ChunkDraft]:
    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return _generic(text, path, "yaml", source_type)
    if isinstance(data, dict) and ("openapi" in data or "swagger" in data):
        return openapi_chunks(text, data, path, "yaml", source_type)
    if node is None or not isinstance(node, yaml.MappingNode):
        return _generic(text, path, "yaml", source_type)
    ranges = []
    for k, v in node.value:
        key = str(k.value)
        a = k.start_mark.line + 1
        b = max(a, v.end_mark.line + (1 if v.end_mark.column > 0 else 0))
        # nested split for big sections (e.g. CI jobs, compose services)
        if isinstance(v, yaml.MappingNode) and estimate_tokens("\n".join(_lines(text)[a - 1:b])) > get_settings().doc_chunk_target_tokens:
            for k2, v2 in v.value:
                a2 = k2.start_mark.line + 1
                b2 = max(a2, v2.end_mark.line + (1 if v2.end_mark.column > 0 else 0))
                ranges.append((a2, b2, f"{key}.{k2.value}", {}))
        else:
            ranges.append((a, b, key, {}))
    return _bounded(ranges, text, path, "yaml", source_type, "config_section")


# ------------------------------------------------------------------ OpenAPI
def openapi_chunks(text: str, data: dict, path: str, lang: str, source_type: str) -> list[ChunkDraft]:
    """One chunk per path+operation with its line range located textually."""
    lines = _lines(text)
    out: list[ChunkDraft] = []
    paths = data.get("paths") or {}
    for route, ops in paths.items():
        if not isinstance(ops, dict):
            continue
        # locate the route key line
        route_line = next((i + 1 for i, line in enumerate(lines) if re.search(rf"""["']?{re.escape(route)}["']?\s*:""", line)), None)
        if route_line is None:
            continue
        indent = len(lines[route_line - 1]) - len(lines[route_line - 1].lstrip())
        end = route_line
        for j in range(route_line, len(lines)):
            line = lines[j]
            if line.strip() and (len(line) - len(line.lstrip())) <= indent and j + 1 > route_line:
                break
            end = j + 1
        methods = [m.upper() for m in ops if m.lower() in HTTP_METHODS]
        summary = "; ".join(f"{m.upper()} {(ops[m] or {}).get('summary', '')}" for m in ops
                            if m.lower() in HTTP_METHODS and isinstance(ops[m], dict))
        c = _mk("api_operation", text, route_line, end, path, lang, "API_SPECIFICATION", f"paths.{route}",
                {"route": route, "methods": methods})
        c.context_header += f"\nOperations: {summary}"
        out.append(c)
    rest = _generic(text, path, lang, source_type) if not out else []
    return out + rest


# ------------------------------------------------------------------ TOML / INI
_TABLE = re.compile(r"^\s*\[\[?([^\]]+)\]\]?\s*$")


def section_chunks(text: str, path: str, lang: str, source_type: str) -> list[ChunkDraft]:
    lines = _lines(text)
    starts = [(i + 1, m.group(1).strip()) for i, line in enumerate(lines) if (m := _TABLE.match(line))]
    if not starts:
        return _generic(text, path, lang, source_type)
    ranges = []
    if starts[0][0] > 1 and "\n".join(lines[:starts[0][0] - 1]).strip():
        ranges.append((1, starts[0][0] - 1, "(root)", {}))
    for idx, (a, key) in enumerate(starts):
        b = (starts[idx + 1][0] - 1) if idx + 1 < len(starts) else len(lines)
        while b > a and not lines[b - 1].strip():
            b -= 1
        ranges.append((a, b, key, {}))
    return _bounded(ranges, text, path, lang, source_type, "config_section")


# ------------------------------------------------------------------ SQL
def sql_chunks(text: str, path: str, source_type: str) -> list[ChunkDraft]:
    """Split on ';' outside strings/comments, tracking lines."""
    ranges = []
    i, n = 0, len(text)
    stmt_start = 0
    in_s = in_d = in_line = in_block = False
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line:
            in_line = ch != "\n"
        elif in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                i += 1
        elif in_s:
            in_s = ch != "'"
        elif in_d:
            in_d = ch != '"'
        elif ch == "-" and nxt == "-":
            in_line = True
        elif ch == "/" and nxt == "*":
            in_block = True
        elif ch == "'":
            in_s = True
        elif ch == '"':
            in_d = True
        elif ch == ";":
            seg = text[stmt_start:i + 1]
            if seg.strip():
                lead = len(seg) - len(seg.lstrip())
                a = _offset_to_line(text, stmt_start + lead)
                b = _offset_to_line(text, i)
                first = seg.strip().split("\n")[0][:80]
                m = re.match(r"(?i)\s*(create|alter|drop|insert|update|delete|select)\s+(?:or\s+replace\s+)?(table|index|view|into|from|trigger|function)?\s*(?:if\s+not\s+exists\s+)?([\w.\"`]+)?", seg.strip())
                key = " ".join(x for x in (m.groups() if m else ()) if x) or first
                ranges.append((a, b, key, {}))
            stmt_start = i + 1
        i += 1
    tail = text[stmt_start:]
    if tail.strip():
        lead = len(tail) - len(tail.lstrip())
        ranges.append((_offset_to_line(text, stmt_start + lead), len(_lines(text)), "(trailing)", {}))
    if not ranges:
        return _generic(text, path, "sql", source_type)
    return _bounded(ranges, text, path, "sql", source_type, "sql_statement")


# ------------------------------------------------------------------ Dockerfile
def dockerfile_chunks(text: str, path: str, source_type: str) -> list[ChunkDraft]:
    lines = _lines(text)
    starts = [(i + 1, line.strip()) for i, line in enumerate(lines) if re.match(r"(?i)^\s*FROM\s+", line)]
    if len(starts) <= 1:
        return [_mk("docker_stage", text, 1, len(lines), path, "dockerfile", source_type,
                    starts[0][1] if starts else None)] if text.strip() else []
    ranges = []
    if starts[0][0] > 1:
        ranges.append((1, starts[0][0] - 1, "(preamble)", {}))
    for idx, (a, line) in enumerate(starts):
        b = (starts[idx + 1][0] - 1) if idx + 1 < len(starts) else len(lines)
        m = re.search(r"(?i)\bAS\s+(\S+)", line)
        ranges.append((a, b, f"stage:{m.group(1) if m else idx}", {}))
    return _bounded(ranges, text, path, "dockerfile", source_type, "docker_stage")


def _generic(text: str, path: str, lang: str, source_type: str) -> list[ChunkDraft]:
    s = get_settings()
    lines = _lines(text)
    out = []
    for i, (a, b) in enumerate(split_lines(text, 1, len(lines), s.doc_chunk_target_tokens, s.code_chunk_max_tokens,
                                           s.doc_chunk_overlap_tokens)):
        c = _mk("config_text", text, a, b, path, lang, source_type, None)
        c.segment_index = i
        if c.content.strip():
            out.append(c)
    return out


def configuration_chunks(text: str, path: str, language: str | None, source_type: str) -> list[ChunkDraft]:
    lang = (language or "").lower()
    if lang == "json":
        return json_chunks(text, path, source_type)
    if lang == "yaml":
        return yaml_chunks(text, path, source_type)
    if lang in ("toml", "ini", "properties"):
        return section_chunks(text, path, lang, source_type)
    if lang == "sql":
        return sql_chunks(text, path, source_type)
    if lang == "dockerfile":
        return dockerfile_chunks(text, path, source_type)
    return _generic(text, path, lang or "text", source_type)
