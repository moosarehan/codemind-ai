"""Unit tests: AST chunk boundaries, line mapping, oversized splitting, parent-child, documents,
configuration, git history and fallback chunking, deterministic ids."""
from __future__ import annotations

from app.chunking.ast_chunker import AstChunker
from app.chunking.configuration_chunker import configuration_chunks
from app.chunking.document_chunker import markdown_chunks
from app.chunking.fallback_chunker import fallback_chunks, split_lines
from app.chunking.git_chunker import commit_metadata_chunk, diff_chunks, issue_chunk
from app.chunking.parent_child import link_parent_ids
from app.core.config import get_settings
from app.loaders.base import deterministic_chunk_id, point_id_for, sha256_text

PY = '''"""Auth service."""
import os
from datetime import datetime


def register_user(name, password):
    """Create a user."""
    return {"name": name}


def login_user(name, password):
    return register_user(name, password)


def validate_token(token):
    return token == "x"


def logout_user(token):
    pass
'''


def _lines_match(text: str, chunk) -> bool:
    lines = text.split("\n")
    return chunk.content == "\n".join(lines[chunk.start_line - 1:chunk.end_line])


def test_one_chunk_per_function_with_exact_lines():
    res = AstChunker().chunk(PY, "app/auth.py", "python", "SOURCE_CODE")
    funcs = {c.symbol_name: c for c in res.chunks if c.chunk_kind == "function"}
    assert set(funcs) == {"register_user", "login_user", "validate_token", "logout_user"}
    assert funcs["register_user"].qualified_symbol_name == "app.auth.register_user"
    assert (funcs["login_user"].start_line, funcs["login_user"].end_line) == (11, 12)
    for c in res.chunks:
        assert _lines_match(PY, c), c.chunk_kind
    # contextual metadata is in the header, never in the verbatim content
    assert "Signature:" in funcs["login_user"].context_header and "Signature:" not in funcs["login_user"].content
    assert any(c.chunk_kind == "imports" for c in res.chunks)
    assert res.parse_status == "AST_OK"


def test_small_functions_not_split():
    res = AstChunker().chunk(PY, "a.py", "python", "SOURCE_CODE")
    assert not any(c.chunk_kind.endswith("_segment") for c in res.chunks)


def test_oversized_function_split_preserving_lines_and_order():
    body = "".join(f"    value_{i} = compute_something_long(argument_{i}, 'string literal number {i}')\n" for i in range(500))
    src = "def huge(a):\n" + body + "    return a\n"
    res = AstChunker().chunk(src, "m.py", "python", "SOURCE_CODE")
    segs = [c for c in res.chunks if c.chunk_kind == "function_segment"]
    assert len(segs) > 1
    assert [c.segment_index for c in segs] == list(range(len(segs)))
    assert segs[0].start_line == 1 and segs[-1].end_line == src.count("\n")
    assert all(c.qualified_symbol_name == "m.huge" for c in segs)
    assert all("Signature: def huge(a):" in c.context_header for c in segs)
    assert all(_lines_match(src, c) for c in segs)
    max_tok = get_settings().code_chunk_max_tokens
    from app.loaders.base import estimate_tokens
    assert all(estimate_tokens(c.content) <= max_tok for c in segs)


def test_large_class_becomes_parent_and_method_children():
    methods = "".join(f"    def method_{i}(self, x):\n" + "".join(f"        y{j} = x + {j} * 1000000 + len('padding padding padding')\n" for j in range(25)) + "        return x\n\n" for i in range(12))
    src = "class Big(Base):\n    \"\"\"Doc.\"\"\"\n    attr = 1\n\n" + methods
    res = AstChunker().chunk(src, "pkg/big.py", "python", "SOURCE_CODE")
    header = [c for c in res.chunks if c.chunk_kind == "class_header"]
    meths = [c for c in res.chunks if c.chunk_kind == "method"]
    assert len(header) == 1 and len(meths) == 12
    assert header[0].start_line == 1 and "attr = 1" in header[0].content
    assert all(m.parent_chunk_key == header[0].local_key for m in meths)
    assert all(m.qualified_symbol_name.startswith("pkg.big.Big.method_") for m in meths)
    ids = [f"id{i}" for i in range(len(res.chunks))]
    parents = link_parent_ids(res.chunks, ids)
    hdr_id = ids[res.chunks.index(header[0])]
    assert all(parents[res.chunks.index(m)] == hdr_id for m in meths)


def test_typescript_components_interfaces_and_classes():
    ts = ('import { api } from "./client";\n\nexport interface User { id: number }\n\n'
          'export const LoginForm = ({ onSubmit }: Props) => {\n  return null;\n};\n\n'
          'export async function login(email: string) {\n  return api.post("/auth/login", { email });\n}\n')
    res = AstChunker().chunk(ts, "src/auth.ts", "typescript", "SOURCE_CODE")
    kinds = {(c.chunk_kind, c.symbol_name) for c in res.chunks}
    assert ("type", "User") in kinds and ("function", "LoginForm") in kinds and ("function", "login") in kinds


def test_parse_failure_falls_back_with_line_numbers():
    garbage = "def (((\n" * 40
    res = AstChunker().chunk(garbage, "bad.py", "python", "SOURCE_CODE")
    assert res.parse_status == "FALLBACK"
    assert all(c.fallback_parsed and c.symbol_name is None for c in res.chunks)
    assert all(_lines_match(garbage, c) for c in res.chunks)


def test_unsupported_language_fallback():
    chunks = fallback_chunks("line1\nline2\n", "x.weird", None, "SOURCE_CODE", "no_grammar")
    assert chunks and chunks[0].fallback_parsed and chunks[0].start_line == 1


def test_split_lines_covers_everything_with_bounded_overlap():
    text = "\n".join(f"line {i} " + "w " * 40 for i in range(1, 201))
    ranges = split_lines(text, 1, 200, 300, 500, 40)
    assert ranges[0][0] == 1 and ranges[-1][1] == 200
    for (a1, b1), (a2, b2) in zip(ranges, ranges[1:]):
        assert a2 <= b1 + 1 and a2 > a1  # contiguous or overlapping, always progressing


def test_markdown_heading_aware_with_code_and_tables():
    md = ("# Title\n\nIntro.\n\n## Install\n\n```bash\npip install x\n```\n\n## API\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
          "### Auth\n\nTokens expire.\n")
    chunks = markdown_chunks(md, "README.md", "DOCUMENTATION")
    paths = [c.metadata["heading_path"] for c in chunks]
    assert any(p[-1] == "Auth" and p[0] == "Title" for p in paths)
    install = next(c for c in chunks if "pip install x" in c.content)
    assert "```bash" in install.content and install.content.count("```") == 2  # fence intact
    table = next(c for c in chunks if "| 1 | 2 |" in c.content)
    assert "|---|---|" in table.content
    lines = md.split("\n")
    for c in chunks:
        assert c.content == "\n".join(lines[c.start_line - 1:c.end_line])


def test_json_yaml_sql_dockerfile_chunks():
    js = '{\n  "name": "app",\n  "scripts": {\n    "dev": "vite"\n  },\n  "dependencies": {\n    "react": "18"\n  }\n}\n'
    cj = configuration_chunks(js, "package.json", "json", "CONFIGURATION")
    assert any("scripts" in (c.qualified_symbol_name or "") for c in cj)
    y = "services:\n  api:\n    image: x\n  db:\n    image: y\nvolumes:\n  data: {}\n"
    cy = configuration_chunks(y, "compose.yml", "yaml", "CONFIGURATION")
    assert any("services" in (c.qualified_symbol_name or "") for c in cy)
    sql = "CREATE TABLE users (id int);\n-- comment; not a split\nINSERT INTO users VALUES ('a;b');\nCREATE INDEX ix ON users(id);\n"
    cs = configuration_chunks(sql, "schema.sql", "sql", "DATABASE_SCHEMA")
    assert sum("users" in c.content for c in cs) >= 1 and all(c.start_line for c in cs)
    df = "FROM python:3.12 AS build\nRUN pip install x\nFROM python:3.12-slim\nCOPY --from=build /x /x\n"
    cd = configuration_chunks(df, "Dockerfile", "dockerfile", "CONFIGURATION")
    assert len(cd) >= 1 and "FROM python:3.12 AS build" in cd[0].content


def test_openapi_operations():
    spec = "openapi: 3.0.0\npaths:\n  /users:\n    get:\n      summary: List users\n  /login:\n    post:\n      summary: Log in\n"
    chunks = configuration_chunks(spec, "openapi.yaml", "yaml", "API_SPECIFICATION")
    routes = {c.metadata.get("route") for c in chunks}
    assert {"/users", "/login"} <= routes


def test_git_chunks():
    c = {"sha": "a" * 40, "parents": ["b" * 40], "author_name": "Dev", "committed_at": "2026-01-01T00:00:00", "message": "Fix token expiry (#3)",
         "issue_refs": ["#3"], "files": [{"path": "app/security.py", "old_path": None, "change_type": "M", "additions": 3, "deletions": 1,
                                          "diff": "--- a/app/security.py\n+++ b/app/security.py\n@@ -10,2 +10,4 @@ def validate_token\n-    return p\n+    if exp < now:\n+        raise E\n"}]}
    meta = commit_metadata_chunk(c, "https://github.com/o/r")
    assert meta.commit_sha == c["sha"] and "Fix token expiry" in meta.content and meta.source_url.endswith(c["sha"])
    diffs = diff_chunks(c, None)
    assert diffs[0].file_path == "app/security.py" and diffs[0].metadata["hunks"][0]["new_start"] == 10
    ic = issue_chunk({"external_id": "#3", "title": "Expired tokens accepted", "body": "bug", "state": "closed", "labels": ["bug"]})
    assert ic.source_type == "ISSUE" and "#3" in ic.content


def test_deterministic_chunk_ids():
    h = sha256_text("x")
    a = deterministic_chunk_id("snap", "a.py", "a.f", 1, 3, h, "function")
    assert a == deterministic_chunk_id("snap", "a.py", "a.f", 1, 3, h, "function")
    assert a != deterministic_chunk_id("snap2", "a.py", "a.f", 1, 3, h, "function")
    assert a != deterministic_chunk_id("snap", "a.py", "a.f", 1, 4, h, "function")
    assert point_id_for(a) == point_id_for(a) and len(point_id_for(a)) == 36
