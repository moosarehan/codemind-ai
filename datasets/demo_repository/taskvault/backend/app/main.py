"""TaskVault FastAPI application factory."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import connect, init_db
from .ratelimit import SlidingWindowLimiter
from .routers import auth, files, users


def create_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(title="TaskVault API", version="1.2.0")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"])
    app.state.db = connect(db_path)
    init_db(app.state.db)
    app.state.login_limiter = SlidingWindowLimiter(settings.login_rate_limit_per_minute)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(files.router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = None  # created by the ASGI server via create_app()
