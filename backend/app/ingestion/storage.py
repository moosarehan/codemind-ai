"""Controlled repository storage.

Layout (under REPOSITORY_STORAGE_PATH):
    <repository_id>/source/          working tree (git checkout or extracted ZIP root)
    <repository_id>/incoming/<id>/   staging area for uploads before they replace source/
    <repository_id>/blobs/ab/<sha256> content-addressed copies of every indexed file, so the source
                                      viewer can show the exact file of *any* preserved snapshot
"""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from app.core.config import get_settings


def repo_root(repository_id: str) -> Path:
    uuid.UUID(repository_id)  # validates format: never build paths from arbitrary input
    return get_settings().repository_storage / repository_id


def source_dir(repository_id: str) -> Path:
    return repo_root(repository_id) / "source"


def incoming_dir(repository_id: str, token: str) -> Path:
    uuid.UUID(token)
    return repo_root(repository_id) / "incoming" / token


def blob_path(repository_id: str, content_hash: str) -> Path:
    if len(content_hash) != 64 or any(c not in "0123456789abcdef" for c in content_hash):
        raise ValueError("invalid content hash")
    return repo_root(repository_id) / "blobs" / content_hash[:2] / content_hash


def store_blob(repository_id: str, content_hash: str, src: Path) -> None:
    dst = blob_path(repository_id, content_hash)
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    shutil.copyfile(src, tmp)
    tmp.replace(dst)


def read_blob(repository_id: str, content_hash: str) -> bytes | None:
    p = blob_path(repository_id, content_hash)
    return p.read_bytes() if p.is_file() else None


def replace_source(repository_id: str, new_root: Path) -> Path:
    """Swap an extracted upload into place as the repository's source tree."""
    src = source_dir(repository_id)
    old = repo_root(repository_id) / f"source.old.{uuid.uuid4().hex[:8]}"
    if src.exists():
        src.rename(old)
    shutil.move(str(new_root), str(src))
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)
    return src


def delete_repository_storage(repository_id: str) -> None:
    root = repo_root(repository_id)
    if root.exists():
        shutil.rmtree(root, ignore_errors=True)


def safe_join(base: Path, rel: str) -> Path:
    """Resolve rel under base, refusing traversal, absolute paths and symlinks."""
    if not rel or rel.startswith(("/", "\\")) or ":" in rel or "\x00" in rel:
        raise ValueError("invalid path")
    parts = rel.replace("\\", "/").split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError("invalid path")
    target = (base / Path(*parts)).resolve()
    base_r = base.resolve()
    if base_r not in target.parents:
        raise ValueError("path escapes repository")
    cur = base_r
    for p in parts:
        cur = cur / p
        if cur.is_symlink():
            raise ValueError("symbolic links are not served")
    return target
