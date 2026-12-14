"""Safe ZIP extraction.

Protections: magic-byte and size validation, ZIP Slip / absolute path / drive-letter rejection,
symbolic-link rejection, entry count and total extracted size limits enforced while streaming
(not trusting header sizes), compression-ratio bomb detection, nested-root detection, and
sanitization of any bundled `.git` directory so that no hooks or repository-local git
configuration (fsmonitor, external diff, filters) from the upload can ever execute.
"""
from __future__ import annotations

import shutil
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from app.core.config import get_settings


class UnsafeArchiveError(ValueError):
    pass


@dataclass
class ExtractionResult:
    root: Path
    file_count: int
    total_bytes: int
    skipped_symlinks: list[str] = field(default_factory=list)
    has_git: bool = False
    nested_root: str | None = None


MAX_RATIO = 200  # uncompressed/compressed per entry


def validate_zip_upload(path: Path) -> None:
    s = get_settings()
    size = path.stat().st_size
    if size == 0:
        raise UnsafeArchiveError("The uploaded file is empty")
    if size > s.max_upload_size_mb * 1024 * 1024:
        raise UnsafeArchiveError(f"Archive exceeds the {s.max_upload_size_mb} MB upload limit")
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic not in (b"PK\x03\x04", b"PK\x05\x06"):
        raise UnsafeArchiveError("The uploaded file is not a ZIP archive")
    if not zipfile.is_zipfile(path):
        raise UnsafeArchiveError("The uploaded file is not a valid ZIP archive")


def _safe_member_path(name: str) -> PurePosixPath | None:
    n = name.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        raise UnsafeArchiveError(f"Archive contains an absolute path: {name!r}")
    p = PurePosixPath(n)
    if any(part == ".." for part in p.parts):
        raise UnsafeArchiveError(f"Archive contains a path traversal entry: {name!r}")
    if any(":" in part for part in p.parts):  # NTFS alternate data streams / device names
        raise UnsafeArchiveError(f"Archive contains an invalid path: {name!r}")
    parts = [x for x in p.parts if x not in ("", ".")]
    if not parts:
        return None
    return PurePosixPath(*parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return stat.S_ISLNK(mode)


def extract_zip(archive: Path, dest: Path) -> ExtractionResult:
    s = get_settings()
    max_total = s.max_extracted_size_mb * 1024 * 1024
    max_files = s.max_file_count * 3  # archive may contain excluded files too
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    total = 0
    count = 0
    skipped_links: list[str] = []
    with zipfile.ZipFile(archive) as zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise UnsafeArchiveError(f"Archive has too many entries ({len(infos)})")
        # Validate every path before writing anything.
        plan: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
        for info in infos:
            rel = _safe_member_path(info.filename)
            if rel is None:
                continue
            if _is_symlink(info):
                skipped_links.append(str(rel))
                continue
            plan.append((info, rel))
        for info, rel in plan:
            target = (dest / Path(*rel.parts)).resolve()
            if dest_resolved not in target.parents and target != dest_resolved:
                raise UnsafeArchiveError(f"Archive entry escapes the extraction directory: {info.filename!r}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if info.compress_size > 0 and info.file_size / max(1, info.compress_size) > MAX_RATIO and info.file_size > 10 * 1024 * 1024:
                raise UnsafeArchiveError("Archive looks like a decompression bomb")
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with zf.open(info) as src, open(target, "wb") as out:
                while True:
                    block = src.read(1 << 16)
                    if not block:
                        break
                    written += len(block)
                    total += len(block)
                    if total > max_total:
                        raise UnsafeArchiveError(f"Archive exceeds the {s.max_extracted_size_mb} MB extracted size limit")
                    out.write(block)
            count += 1
    root, nested = _detect_root(dest)
    has_git = (root / ".git").is_dir()
    if has_git:
        sanitize_git_dir(root / ".git")
    return ExtractionResult(root=root, file_count=count, total_bytes=total, skipped_symlinks=skipped_links,
                            has_git=has_git, nested_root=nested)


def _detect_root(dest: Path) -> tuple[Path, str | None]:
    """If the archive wraps everything in one top-level folder (e.g. repo-main/), use it as root."""
    cur = dest
    nested: list[str] = []
    for _ in range(3):
        entries = [e for e in cur.iterdir() if e.name not in ("__MACOSX", ".DS_Store")]
        if len(entries) == 1 and entries[0].is_dir() and entries[0].name != ".git":
            cur = entries[0]
            nested.append(entries[0].name)
        else:
            break
    return cur, ("/".join(nested) or None)


SAFE_GIT_CONFIG = "[core]\n\trepositoryformatversion = 0\n\tfilemode = false\n\tbare = false\n\tsymlinks = false\n"


def sanitize_git_dir(git_dir: Path) -> None:
    """Neutralize an uploaded .git directory: drop hooks, replace config, remove info/attributes."""
    hooks = git_dir / "hooks"
    if hooks.exists():
        shutil.rmtree(hooks, ignore_errors=True)
    (git_dir / "config").write_text(SAFE_GIT_CONFIG, encoding="utf-8")
    for rel in ("info/attributes", "modules"):
        p = git_dir / rel
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists():
            p.unlink()
