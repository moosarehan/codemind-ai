"""Blob storage on the local filesystem.

Stored names are generated UUIDs, never user-supplied file names, so uploads cannot escape the
storage directory.
"""
import os
import re
from pathlib import Path

from .config import settings

_SAFE_NAME = re.compile(r"^[0-9a-f]{32}$")


def _path(stored_name: str) -> Path:
    if not _SAFE_NAME.match(stored_name):
        raise ValueError("invalid stored file name")
    base = Path(os.environ.get("TASKVAULT_STORAGE", settings.storage_dir))
    base.mkdir(parents=True, exist_ok=True)
    return base / stored_name


def write_blob(stored_name: str, content: bytes) -> None:
    _path(stored_name).write_bytes(content)


def open_blob(stored_name: str):
    return open(_path(stored_name), "rb")


def delete_blob(stored_name: str) -> None:
    p = _path(stored_name)
    if p.exists():
        p.unlink()
