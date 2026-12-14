"""Application configuration loaded from the project-root .env file.

All relative paths are resolved against the project root so that the API server and the
indexing worker (separate processes, possibly started from different folders) always point at
the same SQLite files, Qdrant collection and repository storage.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE = PROJECT_ROOT / ".env"


def _resolve(p: str | Path) -> Path:
    path = Path(p)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ENV_FILE), env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    app_secret_key: str = Field(default="", repr=False)
    session_ttl_hours: int = 24
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    api_rate_limit_per_minute: int = 120
    chat_rate_limit_per_minute: int = 20

    database_url: str = "sqlite:///./data/codemind.db"
    sqlite_busy_timeout_ms: int = 10000
    sqlite_wal_enabled: bool = True

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = Field(default=None, repr=False)
    qdrant_collection: str = "codemind_chunks"
    qdrant_timeout_seconds: int = 180

    llm_provider: str = "nvidia"
    nvidia_api_key: str = Field(default="", repr=False)
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    llm_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    llm_temperature: float = 0.2
    llm_reflection_temperature: float = 0.0
    llm_max_output_tokens: int = 2048
    llm_enable_thinking: bool = False
    llm_context_window_tokens: int = 128000
    dense_embedding_model: str = "nvidia/nemotron-3.5-embed-1b"
    dense_embedding_dimensions: int | None = None
    dense_embedding_max_input_tokens: int = 8192
    sparse_embedding_model: str = "Qdrant/bm25"

    nvidia_request_timeout_seconds: float = 120
    nvidia_max_retries: int = 3
    nvidia_max_concurrent_requests: int = 2
    nvidia_embedding_batch_size: int = 8
    nvidia_requests_per_minute: int | None = None

    indexing_worker_poll_seconds: float = 2
    indexing_max_attempts: int = 3
    indexing_job_lease_seconds: int = 300

    checkpointer_backend: str = "sqlite"
    checkpoint_database_path: str = "./data/checkpoints.db"
    repository_storage_path: str = "./data/repositories"

    max_upload_size_mb: int = 100
    max_extracted_size_mb: int = 500
    max_file_count: int = 20000
    max_file_size_kb: int = 1024
    max_git_commits: int = 300
    max_indexing_concurrency: int = 2
    git_allowed_hosts: str = "github.com"

    max_retrieval_retries: int = 3
    max_generation_retries: int = 2
    max_graph_steps: int = 60
    max_execution_seconds: int = 300
    max_evidence_context_tokens: int = 24000
    retrieval_decision_min_confidence: float = 0.7

    dense_top_k: int = 30
    sparse_top_k: int = 30
    final_top_k: int = 10

    usefulness_threshold: int = 4
    # Latency controls (see docs/ARCHITECTURE.md "Latency"):
    stream_answer_tokens: bool = True        # stream draft answer tokens to the chat UI (labelled unverified)
    grounding_single_call: bool = True       # ISSUP: extract + verify claims in one LLM call instead of two
    partial_evidence_generates: bool = False  # opt-in: PARTIAL sufficiency with required sources covered -> generate (faster, measured lower correctness)

    code_chunk_target_tokens: int = 700
    code_chunk_max_tokens: int = 1200
    code_chunk_overlap_tokens: int = 60
    doc_chunk_target_tokens: int = 650
    doc_chunk_overlap_tokens: int = 80

    docling_enable_ocr: bool = False

    github_client_id: str | None = None
    github_client_secret: str | None = Field(default=None, repr=False)
    github_oauth_redirect_url: str = "http://localhost:8000/api/integrations/github/oauth/callback"
    frontend_url: str = "http://localhost:5173"

    # Public deployments: turn registration off, or require an invite code to create an account.
    registration_enabled: bool = True
    registration_invite_code: str | None = Field(default=None, repr=False)

    jira_base_url: str | None = None
    jira_email: str | None = None
    jira_api_token: str | None = Field(default=None, repr=False)

    @field_validator("dense_embedding_dimensions", "nvidia_requests_per_minute", "qdrant_api_key",
                     "github_client_id", "github_client_secret", "jira_base_url", "jira_email",
                     "jira_api_token", mode="before")
    @classmethod
    def _empty_to_none(cls, v):
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @model_validator(mode="after")
    def _validate(self):
        if self.llm_provider.lower() != "nvidia":
            raise ValueError("LLM_PROVIDER must be 'nvidia'; other providers are not supported.")
        if self.usefulness_threshold < 1 or self.usefulness_threshold > 5:
            raise ValueError("USEFULNESS_THRESHOLD must be between 1 and 5")
        for name in ("max_retrieval_retries", "max_generation_retries"):
            if getattr(self, name) < 0 or getattr(self, name) > 10:
                raise ValueError(f"{name.upper()} must be between 0 and 10")
        return self

    # ---- derived values -------------------------------------------------
    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def sqlite_path(self) -> Path:
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            raise ValueError("DATABASE_URL must be a sqlite:/// URL")
        return _resolve(self.database_url[len(prefix):])

    @property
    def resolved_database_url(self) -> str:
        return f"sqlite:///{self.sqlite_path.as_posix()}"

    @property
    def checkpoint_path(self) -> Path:
        return _resolve(self.checkpoint_database_path)

    @property
    def repository_storage(self) -> Path:
        return _resolve(self.repository_storage_path)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def git_allowed_host_list(self) -> list[str]:
        return [h.strip().lower() for h in self.git_allowed_hosts.split(",") if h.strip()]

    def missing_required(self) -> list[str]:
        missing = []
        if not self.nvidia_api_key:
            missing.append("NVIDIA_API_KEY")
        if not self.app_secret_key or len(self.app_secret_key) < 32:
            missing.append("APP_SECRET_KEY (at least 32 characters)")
        return missing

    def ensure_directories(self) -> None:
        for p in (self.sqlite_path.parent, self.checkpoint_path.parent, self.repository_storage):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
