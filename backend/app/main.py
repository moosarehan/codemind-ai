"""CodeMind AI FastAPI application.

Run (from backend/):  .venv\\Scripts\\python.exe -m uvicorn app.main:app --port 8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import auth, chat, conversations, integrations, intelligence, jobs, repositories, system, workspaces
from app.api.common import error_body, install_error_handlers
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.security import rate_limiter
from app.memory.checkpoint import CheckpointManager

log = get_logger("codemind.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    s = get_settings()
    missing = s.missing_required()
    if missing:
        raise RuntimeError(f"Missing required configuration: {', '.join(missing)}")
    from app.database.migrate import upgrade_to_head

    upgrade_to_head()
    app.state.checkpoints = CheckpointManager()
    await app.state.checkpoints.open()
    app.state.nvidia_preflight = None
    if s.app_env != "test":
        try:
            from app.api.system import nvidia_preflight

            app.state.nvidia_preflight = await nvidia_preflight()
            if not app.state.nvidia_preflight.get("ok"):
                log.error("NVIDIA preflight failed: %s", {k: v for k, v in app.state.nvidia_preflight.items() if "error" in k})
        except Exception as exc:  # do not block startup; /ready reports it
            log.error("NVIDIA preflight error: %s", type(exc).__name__)
    log.info("CodeMind API ready (LLM %s, embeddings %s)", s.llm_model, s.dense_embedding_model)
    yield
    from app.self_rag.runner import reset_graph

    reset_graph()
    await app.state.checkpoints.close()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="CodeMind AI", version="1.0.0", lifespan=lifespan,
                  description="Self-Reflective RAG codebase intelligence assistant (NVIDIA + Qdrant + LangGraph + SQLite).")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def security_and_rate_limit(request: Request, call_next):
        if request.url.path.startswith("/api/") and request.method != "OPTIONS":
            key = request.headers.get("Authorization", "")[-16:] or (request.client.host if request.client else "?")
            if not rate_limiter.check(f"api:{key}", s.api_rate_limit_per_minute):
                return JSONResponse(error_body("rate_limited", "Too many requests"), status_code=429,
                                    headers={"Retry-After": "60"})
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store") if request.url.path.startswith("/api/") else None
        return response

    install_error_handlers(app)
    for r in (system.router, auth.router, workspaces.router, repositories.router, jobs.router, conversations.router,
              chat.router, intelligence.router, integrations.router):
        app.include_router(r)
    return app


app = create_app()
