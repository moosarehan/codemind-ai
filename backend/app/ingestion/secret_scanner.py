"""Best-effort secret detection and line-preserving redaction.

Redaction happens before any content is embedded, stored as a chunk, or sent to the NVIDIA API.
Line structure is preserved exactly (no newlines are added or removed) so citations keep their
original line numbers. This is pattern-based and cannot detect every possible secret.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

REDACTED = "[REDACTED]"


@dataclass
class SecretFinding:
    line: int
    kind: str


_TOKEN_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("aws_access_key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("github_pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("nvidia_api_key", re.compile(r"\bnvapi-[A-Za-z0-9_\-]{20,}")),
    ("openai_key", re.compile(r"\bsk-(proj-)?[A-Za-z0-9_\-]{20,}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("stripe_key", re.compile(r"\b(sk|rk)_live_[0-9A-Za-z]{16,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b")),
]

_ASSIGN = re.compile(
    r"""(?ix)
    (?P<key>[A-Za-z0-9_.\-]*(?:password|passwd|pwd|secret|api[_\-]?key|apikey|access[_\-]?key|
        private[_\-]?key|client[_\-]?secret|auth[_\-]?token|access[_\-]?token|refresh[_\-]?token|
        secret[_\-]?key|signing[_\-]?key)[A-Za-z0-9_.\-]*)
    (?P<sep>["']?\s*[:=]\s*)
    (?P<q>["'])(?P<val>[^"'\n]{6,})(?P=q)
    """
)
_URL_CRED = re.compile(r"(?P<pre>[a-zA-Z][a-zA-Z0-9+.\-]*://[^:/\s@]+:)(?P<pw>[^@\s/]{3,})(?P<post>@)")
# dotenv style: UPPER_CASE keys only (case-sensitive), so code like `password = "x"` is handled by _ASSIGN
_DOTENV = re.compile(r"(?m)^(?P<key>[A-Z0-9_]*(?:PASSWORD|SECRET|TOKEN|API_KEY|APIKEY|PRIVATE_KEY)[A-Z0-9_]*)\s*=\s*(?P<val>[^\s#]{6,})\s*$")
_PEM_BEGIN = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_PEM_END = re.compile(r"-----END [A-Z0-9 ]*PRIVATE KEY-----")

_PLACEHOLDER = re.compile(
    r"^(\$\{.*\}|<.*>|\{\{.*\}\}|%\(.*\)s|x{4,}|\*{4,}|changeme|change[_\-]?me|example.*|your[_\-].*|placeholder.*|"
    r"dummy.*|test.*|fake.*|none|null|redacted|\[redacted\])$",
    re.I,
)


def _is_placeholder(val: str) -> bool:
    return bool(_PLACEHOLDER.match(val.strip()))


def redact_text(text: str) -> tuple[str, list[SecretFinding]]:
    findings: list[SecretFinding] = []
    lines = text.split("\n")
    in_pem = False
    for i, line in enumerate(lines):
        lineno = i + 1
        if in_pem:
            if _PEM_END.search(line):
                in_pem = False
            else:
                lines[i] = REDACTED if line.strip() else line
            continue
        if _PEM_BEGIN.search(line):
            findings.append(SecretFinding(lineno, "private_key"))
            in_pem = not _PEM_END.search(line)
            continue
        new = line
        for kind, pat in _TOKEN_PATTERNS:
            if pat.search(new):
                findings.append(SecretFinding(lineno, kind))
                new = pat.sub(REDACTED, new)

        def _assign(m: re.Match) -> str:
            if _is_placeholder(m.group("val")) or REDACTED in m.group("val"):
                return m.group(0)
            findings.append(SecretFinding(lineno, "credential_assignment"))
            return f"{m.group('key')}{m.group('sep')}{m.group('q')}{REDACTED}{m.group('q')}"

        new = _ASSIGN.sub(_assign, new)

        def _url(m: re.Match) -> str:
            if _is_placeholder(m.group("pw")):
                return m.group(0)
            findings.append(SecretFinding(lineno, "url_credentials"))
            return f"{m.group('pre')}{REDACTED}{m.group('post')}"

        new = _URL_CRED.sub(_url, new)

        def _env(m: re.Match) -> str:
            if _is_placeholder(m.group("val").strip("'\"")) or REDACTED in m.group("val"):
                return m.group(0)
            findings.append(SecretFinding(lineno, "dotenv_secret"))
            return f"{m.group('key')}={REDACTED}"

        new = _DOTENV.sub(_env, new)
        lines[i] = new
    return "\n".join(lines), findings


# Filenames that are never indexed because they typically contain credentials.
SENSITIVE_FILE_RE = re.compile(
    r"(^|/)(\.env(\.(?!example$|sample$|template$)[^/]*)?|.*\.(pem|key|p12|pfx|jks|keystore|ppk|kdbx)|id_(rsa|dsa|ecdsa|ed25519)(\.pub)?|"
    r"credentials(\.json)?|secrets?\.(json|ya?ml|toml)|\.npmrc|\.pypirc|\.netrc|\.htpasswd|service[-_]account.*\.json)$",
    re.I,
)


def is_sensitive_file(path: str) -> bool:
    return bool(SENSITIVE_FILE_RE.search(path))
