"""RepositoryScanner: recursive, .gitignore-aware discovery and classification of repository files.

Never follows symbolic links, never reads `.git` internals as documents, and skips dependency,
build, cache, binary, minified, generated, lockfile and credential files.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from app.core.config import get_settings
from app.ingestion.classifier import classify
from app.ingestion.secret_scanner import is_sensitive_file

EXCLUDED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", ".env", "__pycache__", ".idea", "dist", "build",
    "coverage", ".coverage", "htmlcov", ".tox", ".nox", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".next",
    ".nuxt", ".svelte-kit", ".parcel-cache", ".cache", ".turbo", "target", "bower_components", "vendor", ".gradle",
    ".terraform", "site-packages", ".eggs", "out", "obj", ".angular", "storybook-static", ".docusaurus",
}
VSCODE_ALLOWED = {"launch.json", "tasks.json", "extensions.json"}
LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "pipfile.lock", "cargo.lock",
             "composer.lock", "uv.lock", "gemfile.lock", "go.sum", "bun.lockb", "packages.lock.json"}
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".svg", ".webp", ".tiff", ".psd", ".mp3", ".mp4", ".wav",
    ".avi", ".mov", ".mkv", ".flac", ".ogg", ".webm", ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar",
    ".jar", ".war", ".exe", ".dll", ".so", ".dylib", ".bin", ".o", ".a", ".lib", ".class", ".pyc", ".pyo", ".whl",
    ".woff", ".woff2", ".ttf", ".otf", ".eot", ".db", ".sqlite", ".sqlite3", ".parquet", ".pkl", ".npy", ".npz",
    ".onnx", ".pt", ".h5", ".dat", ".iso", ".dmg", ".map", ".lockb",
}
GENERATED_RE = re.compile(r"(_pb2(_grpc)?\.py$|\.pb\.go$|\.generated\.\w+$|\.g\.dart$|\.min\.(js|css)$|-bundle\.js$|\.bundle\.js$|\.chunk\.js$)", re.I)


@dataclass
class DiscoveredFile:
    path: str  # repository-relative POSIX path
    abs_path: Path
    size: int
    category: str
    language: str | None
    content_hash: str


@dataclass
class ScanResult:
    files: list[DiscoveredFile] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


# ------------------------------------------------------------------ gitignore
class _Rule:
    __slots__ = ("base", "regex", "negate", "dir_only")

    def __init__(self, base: str, pattern: str):
        self.base = base
        self.negate = pattern.startswith("!")
        if self.negate:
            pattern = pattern[1:]
        if pattern.startswith("\\"):
            pattern = pattern[1:]
        self.dir_only = pattern.endswith("/")
        pattern = pattern.rstrip("/")
        anchored = "/" in pattern
        pattern = pattern.lstrip("/")
        self.regex = re.compile(_glob_to_regex(pattern, anchored))

    def matches(self, rel: str, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False
        if self.base:
            if not rel.startswith(self.base + "/"):
                return False
            rel = rel[len(self.base) + 1:]
        return bool(self.regex.match(rel))


def _glob_to_regex(pat: str, anchored: bool) -> str:
    i, out = 0, []
    while i < len(pat):
        c = pat[i]
        if c == "*":
            if i + 1 < len(pat) and pat[i + 1] == "*":
                i += 2
                if i < len(pat) and pat[i] == "/":
                    i += 1
                    out.append("(?:.*/)?")
                else:
                    out.append(".*")
                continue
            out.append("[^/]*")
        elif c == "?":
            out.append("[^/]")
        elif c == "[":
            j = pat.find("]", i)
            if j == -1:
                out.append(re.escape(c))
            else:
                out.append("[" + pat[i + 1:j].replace("\\", "\\\\") + "]")
                i = j
        else:
            out.append(re.escape(c))
        i += 1
    body = "".join(out)
    prefix = "^" if anchored else "^(?:.*/)?"
    return prefix + body + "(?:/.*)?$"


def _load_gitignore(dir_abs: Path, base_rel: str) -> list[_Rule]:
    gi = dir_abs / ".gitignore"
    rules: list[_Rule] = []
    if gi.is_file() and not gi.is_symlink():
        try:
            for raw in gi.read_text(encoding="utf-8", errors="ignore").splitlines()[:2000]:
                line = raw.rstrip()
                if not line or line.startswith("#"):
                    continue
                rules.append(_Rule(base_rel, line))
        except OSError:
            pass
    return rules


def _ignored(rules: list[_Rule], rel: str, is_dir: bool) -> bool:
    ignored = False
    for r in rules:
        if r.matches(rel, is_dir):
            ignored = not r.negate
    return ignored


# ------------------------------------------------------------------ helpers
def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def _looks_binary(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(8192)
    except OSError:
        return True
    return b"\x00" in head


def _looks_minified(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(65536)
    except OSError:
        return False
    lines = head.split(b"\n")
    if not lines:
        return False
    longest = max(len(line) for line in lines)
    avg = len(head) / max(1, len(lines))
    return longest > 5000 or avg > 400


class RepositoryScanner:
    def __init__(self, root: Path, include_lockfiles: bool = False, extra_excludes: list[str] | None = None):
        s = get_settings()
        self.root = root.resolve()
        self.include_lockfiles = include_lockfiles
        self.max_file_bytes = s.max_file_size_kb * 1024
        self.max_files = s.max_file_count
        self.extra_rules = [_Rule("", p) for p in (extra_excludes or []) if p.strip()]

    def scan(self) -> ScanResult:
        result = ScanResult()
        self._walk(self.root, "", list(self.extra_rules), result)
        result.files.sort(key=lambda f: f.path)
        return result

    def _walk(self, dir_abs: Path, rel: str, rules: list[_Rule], result: ScanResult) -> None:
        rules = rules + _load_gitignore(dir_abs, rel)
        try:
            entries = sorted(os.scandir(dir_abs), key=lambda e: e.name)
        except OSError as exc:
            result.warnings.append(f"Cannot read directory {rel or '.'}: {exc.strerror}")
            return
        for entry in entries:
            child_rel = f"{rel}/{entry.name}" if rel else entry.name
            if entry.is_symlink():
                result.skip("symlink")
                continue
            if entry.is_dir(follow_symlinks=False):
                lname = entry.name.lower()
                if lname == ".vscode":
                    self._vscode(Path(entry.path), child_rel, result)
                    continue
                if lname in EXCLUDED_DIRS or lname.endswith(".egg-info"):
                    result.skip("excluded_directory")
                    continue
                if _ignored(rules, child_rel, True):
                    result.skip("gitignored")
                    continue
                self._walk(Path(entry.path), child_rel, rules, result)
            elif entry.is_file(follow_symlinks=False):
                if _ignored(rules, child_rel, False):
                    result.skip("gitignored")
                    continue
                self._consider(Path(entry.path), child_rel, entry.stat(follow_symlinks=False).st_size, result)

    def _vscode(self, dir_abs: Path, rel: str, result: ScanResult) -> None:
        for name in sorted(VSCODE_ALLOWED):
            p = dir_abs / name
            if p.is_file() and not p.is_symlink():
                self._consider(p, f"{rel}/{name}", p.stat().st_size, result)

    def _consider(self, abs_path: Path, rel: str, size: int, result: ScanResult) -> None:
        name = PurePosixPath(rel).name.lower()
        ext = PurePosixPath(rel).suffix.lower()
        if len(result.files) >= self.max_files:
            result.skip("max_file_count_reached")
            return
        if is_sensitive_file(rel):
            result.skip("sensitive_file")
            return
        if name in LOCKFILES and not self.include_lockfiles:
            result.skip("lockfile")
            return
        if ext in BINARY_EXTS:
            result.skip("binary_or_media")
            return
        if GENERATED_RE.search(name):
            result.skip("generated_or_minified")
            return
        category, language = classify(rel)
        if category is None:
            result.skip("unsupported_type")
            return
        is_binary_doc = ext in (".pdf", ".docx")
        limit = self.max_file_bytes * (20 if is_binary_doc else 1)
        if size > limit:
            result.skip("file_too_large")
            return
        if size == 0:
            result.skip("empty_file")
            return
        if not is_binary_doc:
            if _looks_binary(abs_path):
                result.skip("binary_content")
                return
            if ext in (".js", ".css", ".json") and _looks_minified(abs_path):
                result.skip("generated_or_minified")
                return
        result.files.append(DiscoveredFile(rel, abs_path, size, category, language, file_sha256(abs_path)))
