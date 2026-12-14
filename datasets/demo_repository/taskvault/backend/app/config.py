"""Runtime configuration for the TaskVault API.

Values are read from environment variables so that secrets never live in the repository.
"""
import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_path: str = os.environ.get("TASKVAULT_DB", "taskvault.db")
    storage_dir: str = os.environ.get("TASKVAULT_STORAGE", "storage")
    secret_key: str = os.environ.get("TASKVAULT_SECRET_KEY", "")
    token_issuer: str = "taskvault"
    # Access tokens are short-lived; see issue #5 for the reasoning behind 30 minutes.
    access_token_expire_minutes: int = int(os.environ.get("TASKVAULT_TOKEN_MINUTES", "30"))
    password_hash_iterations: int = 310_000
    max_upload_bytes: int = 10 * 1024 * 1024
    allowed_extensions: tuple = (".txt", ".pdf", ".png", ".jpg", ".csv", ".md")
    login_rate_limit_per_minute: int = 5
    cors_origins: list = field(default_factory=lambda: ["http://localhost:5173"])


settings = Settings()


def require_secret_key() -> str:
    """Fail fast when the signing key is missing instead of signing tokens with an empty key."""
    if len(settings.secret_key) < 32:
        raise RuntimeError("TASKVAULT_SECRET_KEY must be set to at least 32 characters")
    return settings.secret_key
