"""Common loader interface and the normalized document / chunk structures."""
from __future__ import annotations

import hashlib
import math
import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CHUNKER_VERSION = "1.0"


@dataclass
class LoadContext:
    workspace_id: str
    repository_id: str
    snapshot_id: str
    commit_sha: str | None
    source_url_base: str | None  # e.g. https://github.com/o/r/blob/<sha>  (None for ZIP uploads)


@dataclass
class LoadedDocument:
    """Shared normalized structure produced by every loader (fields may be None when N/A)."""
    document_id: str
    workspace_id: str
    repository_id: str
    snapshot_id: str
    source_type: str
    file_path: str | None
    language: str | None
    content: str
    start_line: int | None = None
    end_line: int | None = None
    page_number: int | None = None
    commit_sha: str | None = None
    symbol_name: str | None = None
    source_url: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChunkDraft:
    source_type: str
    chunk_kind: str
    content: str  # verbatim text used for citations (redacted for secrets, line-preserving)
    file_path: str | None = None
    language: str | None = None
    context_header: str = ""  # contextual metadata used only for the embedding representation
    start_line: int | None = None
    end_line: int | None = None
    page_number: int | None = None
    commit_sha: str | None = None
    symbol_name: str | None = None
    qualified_symbol_name: str | None = None
    parent_symbol_key: str | None = None
    parent_chunk_key: str | None = None  # local key of the parent chunk within the same file
    local_key: str | None = None
    segment_index: int | None = None
    fallback_parsed: bool = False
    source_url: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def embedding_text(self) -> str:
        return (self.context_header.strip() + "\n\n" + self.content).strip() if self.context_header else self.content


class BaseLoader(ABC):
    """Every loader turns one repository file (or external record) into LoadedDocuments."""

    @abstractmethod
    def load(self, path: Path, rel_path: str, language: str | None, category: str, ctx: LoadContext) -> list[LoadedDocument]:
        raise NotImplementedError


# ------------------------------------------------------------------ helpers
def estimate_tokens(text: str) -> int:
    """Conservative token estimate (code tokenizes at roughly 3-4 characters per token)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 3.3))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def deterministic_chunk_id(snapshot_id: str, file_path: str | None, symbol: str | None, start: Any, end: Any,
                           content_hash: str, kind: str = "") -> str:
    key = f"{snapshot_id}|{file_path or ''}|{symbol or ''}|{start}-{end}|{content_hash}|{kind}"
    return hashlib.sha256(key.encode()).hexdigest()[:40]


def point_id_for(chunk_id: str) -> str:
    """Qdrant accepts UUIDs; derive one deterministically from the chunk id."""
    return str(uuid.UUID(hex=hashlib.md5(chunk_id.encode()).hexdigest()))


def new_document_id(snapshot_id: str, key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"codemind:{snapshot_id}:{key}"))


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8", "utf-8-sig"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def module_qname(path: str) -> str:
    """Module-qualified name used consistently by the chunker and the dependency analyser."""
    p = re.sub(r"\.(py|pyi|js|jsx|mjs|cjs|ts|tsx|mts|cts|java|kt|kts|cs|go|rs|c|h|cpp|cc|hpp|rb|php|swift|scala)$", "", path)
    if p.endswith("/__init__"):
        p = p[: -len("/__init__")]
    elif p.endswith("/index") and path.endswith((".js", ".ts", ".tsx", ".jsx")):
        p = p[: -len("/index")]
    return p.replace("/", ".")


def lines_of(text: str, start: int, end: int) -> str:
    """Return 1-based inclusive line range."""
    lines = text.split("\n")
    return "\n".join(lines[start - 1:end])
