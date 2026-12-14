"""File classification: category + language from a repository-relative path."""
from __future__ import annotations

import re
from pathlib import PurePosixPath

SOURCE_CODE = "SOURCE_CODE"
DOCUMENTATION = "DOCUMENTATION"
CONFIGURATION = "CONFIGURATION"
TEST = "TEST"
DATABASE_SCHEMA = "DATABASE_SCHEMA"
MIGRATION = "MIGRATION"
API_SPECIFICATION = "API_SPECIFICATION"
GIT_HISTORY = "GIT_HISTORY"
ISSUE = "ISSUE"
PULL_REQUEST = "PULL_REQUEST"

FILE_CATEGORIES = [SOURCE_CODE, DOCUMENTATION, CONFIGURATION, TEST, DATABASE_SCHEMA, MIGRATION, API_SPECIFICATION]
ALL_SOURCE_TYPES = FILE_CATEGORIES + [GIT_HISTORY, ISSUE, PULL_REQUEST]

# extension -> language (tree-sitter-language-pack names where a grammar exists)
CODE_EXTENSIONS = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "tsx", ".mts": "typescript", ".cts": "typescript",
    ".java": "java", ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp",
    ".cs": "csharp", ".kt": "kotlin", ".kts": "kotlin", ".go": "go", ".rs": "rust", ".rb": "ruby", ".php": "php",
    ".swift": "swift", ".scala": "scala", ".sql": "sql", ".html": "html", ".htm": "html", ".css": "css",
    ".scss": "scss", ".vue": "vue", ".svelte": "svelte", ".sh": "bash", ".ps1": "powershell", ".lua": "lua",
    ".dart": "dart", ".r": "r",
}
DOC_EXTENSIONS = {".md": "markdown", ".markdown": "markdown", ".mdx": "markdown", ".rst": "rst", ".txt": "text",
                  ".adoc": "asciidoc", ".pdf": "pdf", ".docx": "docx"}
CONFIG_EXTENSIONS = {".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".xml": "xml",
                     ".ini": "ini", ".cfg": "ini", ".conf": "ini", ".properties": "properties", ".gradle": "groovy",
                     ".prisma": "prisma", ".graphql": "graphql", ".gql": "graphql", ".proto": "protobuf"}
CONFIG_FILENAMES = {
    "dockerfile": "dockerfile", "containerfile": "dockerfile", "makefile": "make", "procfile": "text",
    "requirements.txt": "requirements", "requirements-dev.txt": "requirements", "pipfile": "toml",
    "setup.cfg": "ini", ".gitignore": "gitignore", ".dockerignore": "gitignore", ".editorconfig": "ini",
    ".env.example": "dotenv", ".env.sample": "dotenv", ".env.template": "dotenv", "go.mod": "gomod",
}
DOC_FILENAMES = {"readme", "changelog", "license", "contributing", "authors", "history", "notice"}
TEST_DIR_NAMES = {"tests", "test", "__tests__", "spec", "specs", "testing", "e2e", "fixtures"}
MIGRATION_DIR_HINTS = ("migrations/", "alembic/versions/", "db/migrate/", "migrate/")

_TEST_FILE_RE = re.compile(r"(^test_.*\.py$|.*_test\.py$|.*_test\.go$|.*\.(test|spec)\.[jt]sx?$|^conftest\.py$|.*Tests?\.(java|cs|kt)$)")
_API_SPEC_RE = re.compile(r"(openapi|swagger|asyncapi)[^/]*\.(ya?ml|json)$", re.I)


def detect_language(path: str) -> str | None:
    p = PurePosixPath(path)
    name = p.name.lower()
    if name in CONFIG_FILENAMES:
        return CONFIG_FILENAMES[name]
    if name.startswith("dockerfile") or name.endswith(".dockerfile"):
        return "dockerfile"
    if name.startswith("docker-compose") or name.startswith("compose."):
        return "yaml"
    if name.startswith("requirements") and name.endswith(".txt"):
        return "requirements"
    ext = p.suffix.lower()
    return CODE_EXTENSIONS.get(ext) or DOC_EXTENSIONS.get(ext) or CONFIG_EXTENSIONS.get(ext)


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    if _TEST_FILE_RE.match(p.name):
        return True
    return any(part.lower() in TEST_DIR_NAMES for part in p.parts[:-1])


def classify(path: str) -> tuple[str | None, str | None]:
    """Return (category, language); category None means unsupported/skip."""
    p = PurePosixPath(path)
    name = p.name.lower()
    lower = path.lower()
    lang = detect_language(path)
    ext = p.suffix.lower()

    if _API_SPEC_RE.search(name) or ext in (".graphql", ".gql"):
        return API_SPECIFICATION, lang
    if any(h in lower for h in MIGRATION_DIR_HINTS) and (ext in (".py", ".sql", ".rb", ".js", ".ts")):
        return MIGRATION, lang
    if ext == ".prisma" or (ext == ".sql" and ("schema" in name or "/schema" in lower)):
        return DATABASE_SCHEMA, lang
    if lang is None:
        stem = name.split(".")[0]
        if stem in DOC_FILENAMES and ext in ("", ".txt", ".md", ".rst"):
            return DOCUMENTATION, "text"
        return None, None
    if ext in CODE_EXTENSIONS and is_test_path(path):
        return TEST, lang
    if is_test_path(path) and ext in (".json", ".yaml", ".yml"):
        return TEST, lang
    if ext in CODE_EXTENSIONS:
        if ext == ".sql":
            return DATABASE_SCHEMA, lang
        return SOURCE_CODE, lang
    # Known configuration file names win over generic extensions (requirements.txt is not documentation).
    if name in CONFIG_FILENAMES or lang in ("requirements", "dockerfile", "dotenv", "gitignore", "make", "gomod"):
        return CONFIGURATION, lang
    if ext in DOC_EXTENSIONS:
        return DOCUMENTATION, lang
    if lower.startswith(".github/workflows/") or ".gitlab-ci" in name:
        return CONFIGURATION, lang
    return CONFIGURATION, lang
