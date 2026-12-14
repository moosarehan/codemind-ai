"""Programmatic Alembic upgrade used on API/worker startup and by scripts/init_db.py.

The API server and the indexing worker are separate processes that may start at the same time,
so the upgrade is serialized with an exclusive cross-process file lock next to the database.
"""
from __future__ import annotations

import logging
from pathlib import Path

import portalocker
from alembic import command
from alembic.config import Config

from app.core.config import get_settings

BACKEND_DIR = Path(__file__).resolve().parents[2]


def alembic_config(url: str | None = None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    if url:
        cfg.attributes["url"] = url
    return cfg


def upgrade_to_head(url: str | None = None) -> None:
    s = get_settings()
    s.ensure_directories()
    lock_dir = s.sqlite_path.parent if url is None else Path(url.replace("sqlite:///", "")).parent
    lock_dir.mkdir(parents=True, exist_ok=True)
    logging.getLogger("alembic").setLevel(logging.WARNING)
    with portalocker.Lock(str(lock_dir / ".migrate.lock"), mode="w", timeout=120):
        command.upgrade(alembic_config(url), "head")
