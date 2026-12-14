"""Health, readiness and non-secret configuration."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import get_current_user
from app.database.models import User
from app.database.session import session_scope
from app.vectorstore.qdrant_client import qdrant_healthy

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request):
    s = get_settings()
    checks: dict[str, dict] = {}
    try:
        with session_scope() as db:
            fk = db.execute(text("PRAGMA foreign_keys")).scalar()
            jm = db.execute(text("PRAGMA journal_mode")).scalar()
            ver = db.execute(text("SELECT version_num FROM alembic_version")).scalar()
        checks["sqlite"] = {"ok": fk == 1, "foreign_keys": fk, "journal_mode": jm, "migration": ver}
    except Exception as exc:
        checks["sqlite"] = {"ok": False, "error": type(exc).__name__}
    ok, msg = qdrant_healthy()
    checks["qdrant"] = {"ok": ok, "detail": msg}
    cm = getattr(request.app.state, "checkpoints", None)
    checks["checkpointer"] = {"ok": bool(cm and cm.saver is not None), "path": str(s.checkpoint_path.name)}
    missing = s.missing_required()
    checks["configuration"] = {"ok": not missing, "missing": missing}
    nv = getattr(request.app.state, "nvidia_preflight", None)
    checks["nvidia"] = nv or {"ok": None, "detail": "not checked"}
    all_ok = all(c.get("ok") is not False for c in checks.values())
    return JSONResponse({"ready": all_ok, "checks": checks}, status_code=200 if all_ok else 503)


@router.get("/api/system/config")
def system_config(_: User = Depends(get_current_user)):
    s = get_settings()
    return {"llm_provider": "nvidia", "base_url": s.nvidia_base_url, "llm_model": s.llm_model,
            "dense_embedding_model": s.dense_embedding_model, "sparse_embedding_model": s.sparse_embedding_model,
            "llm_temperature": s.llm_temperature, "reflection_temperature": s.llm_reflection_temperature,
            "max_output_tokens": s.llm_max_output_tokens, "thinking_enabled": s.llm_enable_thinking,
            "timeout_seconds": s.nvidia_request_timeout_seconds, "max_retries": s.nvidia_max_retries,
            "max_concurrent_requests": s.nvidia_max_concurrent_requests, "context_window_tokens": s.llm_context_window_tokens,
            "max_retrieval_retries": s.max_retrieval_retries, "max_generation_retries": s.max_generation_retries,
            "usefulness_threshold": s.usefulness_threshold, "dense_top_k": s.dense_top_k, "sparse_top_k": s.sparse_top_k,
            "final_top_k": s.final_top_k, "max_upload_size_mb": s.max_upload_size_mb, "max_git_commits": s.max_git_commits}


@router.post("/api/system/nvidia-check")
async def nvidia_check(request: Request, _: User = Depends(get_current_user)):
    request.app.state.nvidia_preflight = await nvidia_preflight()
    return request.app.state.nvidia_preflight


async def nvidia_preflight() -> dict:
    """Live check of both configured NVIDIA models (no credentials are returned)."""
    from app.integrations.model_provider import UsageTracker, get_provider

    p = get_provider()
    out: dict = {"llm_model": get_settings().llm_model, "embedding_model": get_settings().dense_embedding_model}
    t = UsageTracker()
    try:
        text_out = await p.chat([{"role": "user", "content": "Reply with the single word: ok"}], node="preflight",
                                tracker=t, max_tokens=10, temperature=0)
        out["llm_ok"] = bool(text_out.strip())
    except Exception as exc:
        out["llm_ok"], out["llm_error"] = False, f"{type(exc).__name__}: {str(exc)[:200]}"
    try:
        out["embedding_dimensions"] = await p.embedding_dimensions()
        out["embedding_ok"] = True
    except Exception as exc:
        out["embedding_ok"], out["embedding_error"] = False, f"{type(exc).__name__}: {str(exc)[:200]}"
    out["ok"] = bool(out.get("llm_ok") and out.get("embedding_ok"))
    return out
