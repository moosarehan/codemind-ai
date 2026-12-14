"""Securely invoked Git operations.

Security measures applied to every git invocation:
* Argument lists only (never a shell); URLs validated against an https + host allowlist (SSRF).
* Hooks disabled (core.hooksPath -> an empty directory), fsmonitor disabled, symlinks disabled,
  external diff/textconv disabled, file/ext protocols forbidden, submodules never initialized,
  LFS smudge skipped, terminal prompts disabled, system/global config ignored.
* Credentials for private repositories are injected through GIT_CONFIG_* environment variables as
  an http.extraHeader, never on the command line and never in logs or remotes.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from app.core.config import get_settings
from app.core.logging import get_logger, redact

log = get_logger(__name__)

_OWNER_REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9\-]{0,38})$")
_REPO_NAME = re.compile(r"^[A-Za-z0-9._\-]{1,100}$")
_BRANCH = re.compile(r"^(?!-)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/\-]{1,255}(?<!\.lock)(?<!/)$")
SHA_RE = re.compile(r"^[0-9a-f]{7,64}$")


class GitError(RuntimeError):
    pass


class InvalidRepositoryURL(ValueError):
    pass


@dataclass
class ParsedRepoURL:
    host: str
    owner: str
    repo: str

    @property
    def https_url(self) -> str:
        return f"https://{self.host}/{self.owner}/{self.repo}.git"

    @property
    def web_url(self) -> str:
        return f"https://{self.host}/{self.owner}/{self.repo}"


def parse_repo_url(url: str) -> ParsedRepoURL:
    url = (url or "").strip()
    if len(url) > 300:
        raise InvalidRepositoryURL("Repository URL is too long")
    p = urlparse(url)
    if p.scheme != "https":
        raise InvalidRepositoryURL("Only https:// repository URLs are allowed")
    if p.username or p.password:
        raise InvalidRepositoryURL("Credentials must not be embedded in the repository URL")
    if p.port not in (None, 443):
        raise InvalidRepositoryURL("Custom ports are not allowed")
    host = (p.hostname or "").lower()
    if host not in get_settings().git_allowed_host_list:
        raise InvalidRepositoryURL(f"Host '{host}' is not in the allowed git hosts list")
    if p.query or p.fragment:
        raise InvalidRepositoryURL("Repository URL must not contain a query or fragment")
    parts = [x for x in p.path.split("/") if x]
    if len(parts) != 2:
        raise InvalidRepositoryURL("Repository URL must look like https://github.com/<owner>/<repo>")
    owner, repo = parts
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not _OWNER_REPO.match(owner) or not _REPO_NAME.match(repo) or repo in (".", ".."):
        raise InvalidRepositoryURL("Invalid repository owner or name")
    return ParsedRepoURL(host, owner, repo)


def validate_branch(branch: str) -> str:
    if not branch or not _BRANCH.match(branch):
        raise InvalidRepositoryURL("Invalid branch name")
    return branch


def _empty_hooks_dir() -> Path:
    d = get_settings().repository_storage / ".empty-hooks"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _git_env(token: str | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "echo",
        "SSH_ASKPASS": "echo",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_PROTOCOL_FROM_USER": "0",
        "GIT_ALLOW_PROTOCOL": "https",
        "GCM_INTERACTIVE": "never",
    })
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env.update({
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}",
        })
    return env


def _safe_config_args(repo_dir: Path | None = None) -> list[str]:
    args = [
        "-c", f"core.hooksPath={_empty_hooks_dir().as_posix()}",
        "-c", "core.fsmonitor=false",
        "-c", "core.symlinks=false",
        "-c", "core.autocrlf=false",
        "-c", "protocol.file.allow=never",
        "-c", "protocol.ext.allow=never",
        "-c", "submodule.recurse=false",
        "-c", "diff.external=",
        "-c", "credential.helper=",
        "-c", "filter.lfs.smudge=",
        "-c", "filter.lfs.process=",
        "-c", "filter.lfs.required=false",
    ]
    if repo_dir is not None:
        args += ["-c", f"safe.directory={repo_dir.resolve().as_posix()}"]
    return args


def run_git(args: list[str], cwd: Path | None = None, token: str | None = None, timeout: int = 600,
            check: bool = True) -> subprocess.CompletedProcess:
    cmd = ["git", "--no-pager", *_safe_config_args(cwd), *args]
    try:
        proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=_git_env(token), capture_output=True,
                              timeout=timeout, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {args[0]} timed out after {timeout}s") from exc
    except FileNotFoundError as exc:
        raise GitError("git executable not found on PATH") from exc
    if check and proc.returncode != 0:
        raise GitError(f"git {args[0]} failed: {redact(proc.stderr.strip())[:500]}")
    return proc


def list_remote_branches(url: str, token: str | None = None) -> dict:
    """Verify accessibility and list branches (also returns the default branch)."""
    parsed = parse_repo_url(url)
    proc = run_git(["ls-remote", "--symref", parsed.https_url, "HEAD", "refs/heads/*"], token=token, timeout=60, check=False)
    if proc.returncode != 0:
        err = proc.stderr.lower()
        if "not found" in err or "authentication" in err or "could not read" in err or "403" in err:
            raise GitError("Repository is not accessible (it may be private or not exist)")
        raise GitError(f"Could not reach repository: {redact(proc.stderr.strip())[:300]}")
    branches, default = [], None
    for line in proc.stdout.splitlines():
        if line.startswith("ref: ") and line.endswith("\tHEAD"):
            default = line[5:].split("\t")[0].removeprefix("refs/heads/")
        else:
            parts = line.split("\t")
            if len(parts) == 2 and parts[1].startswith("refs/heads/"):
                branches.append({"name": parts[1][len("refs/heads/"):], "sha": parts[0]})
    return {"default_branch": default, "branches": sorted(branches, key=lambda b: b["name"])}


def clone_repository(url: str, branch: str, dest: Path, depth: int, token: str | None = None) -> str:
    parsed = parse_repo_url(url)
    validate_branch(branch)
    if dest.exists() and any(dest.iterdir()):
        raise GitError("Clone destination is not empty")
    dest.parent.mkdir(parents=True, exist_ok=True)
    args = ["clone", "--branch", branch, "--single-branch", "--no-tags", "--no-recurse-submodules",
            "--config", "core.symlinks=false", "--config", "core.hooksPath=" + _empty_hooks_dir().as_posix()]
    if depth > 0:
        args += ["--depth", str(depth)]
    args += ["--", parsed.https_url, str(dest)]
    run_git(args, token=token, timeout=1800)
    return head_sha(dest)


def fetch_and_checkout(repo_dir: Path, branch: str, depth: int, token: str | None = None) -> str:
    validate_branch(branch)
    args = ["fetch", "--no-tags", "--no-recurse-submodules"]
    if depth > 0:
        args += ["--depth", str(depth)]
    args += ["origin", f"refs/heads/{branch}"]
    run_git(args, cwd=repo_dir, token=token, timeout=1800)
    run_git(["checkout", "--force", "--detach", "FETCH_HEAD"], cwd=repo_dir, timeout=600)
    return head_sha(repo_dir)


def head_sha(repo_dir: Path) -> str:
    return run_git(["rev-parse", "HEAD"], cwd=repo_dir, timeout=60).stdout.strip()


def has_git_history(repo_dir: Path) -> bool:
    if not (repo_dir / ".git").exists():
        return False
    proc = run_git(["rev-parse", "--verify", "HEAD"], cwd=repo_dir, timeout=60, check=False)
    return proc.returncode == 0


def is_shallow(repo_dir: Path) -> bool:
    proc = run_git(["rev-parse", "--is-shallow-repository"], cwd=repo_dir, timeout=60, check=False)
    return proc.stdout.strip() == "true"


def show_file_at(repo_dir: Path, sha: str, path: str) -> bytes | None:
    if not SHA_RE.match(sha):
        raise GitError("Invalid commit SHA")
    if path.startswith("-") or ".." in path.split("/"):
        raise GitError("Invalid path")
    cmd = ["git", "--no-pager", *_safe_config_args(repo_dir), "show", "--no-textconv", f"{sha}:{path}"]
    proc = subprocess.run(cmd, cwd=str(repo_dir), env=_git_env(), capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
    return proc.stdout if proc.returncode == 0 else None
