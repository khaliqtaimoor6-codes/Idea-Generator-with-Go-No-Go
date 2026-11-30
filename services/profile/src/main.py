"""M2 Profile, Session and Cache service."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from src.cache import KV, Cache, make_kv
from src.config import Settings, get_settings
from src.db import Database
from src.routes import router
from src.services import Conflict, NotFound, Unauthorized


def create_app(settings: Settings | None = None, kv: KV | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="profile-service")
    app.state.db = Database(settings.database_url)
    app.state.cache = Cache(kv or make_kv(settings.redis_url), settings.verdict_ttl_s,
                            settings.retrieval_ttl_s)
    app.include_router(router)

    @app.exception_handler(IntegrityError)
    async def on_integrity(_: Request, e: IntegrityError) -> JSONResponse:
        # two writers passed the "already exists?" check together; the database decided
        return JSONResponse({"detail": "conflicts with existing data"}, status_code=409)

    for exc, code in ((NotFound, 404), (Conflict, 409), (Unauthorized, 401)):
        def handler(_: Request, e: Exception, code: int = code) -> JSONResponse:
            return JSONResponse({"detail": str(e)}, status_code=code)
        app.add_exception_handler(exc, handler)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> JSONResponse:
        try:
            with app.state.db.engine.connect() as c:
                c.execute(text("SELECT 1"))
            app.state.cache.kv.get("ready-probe")
        except Exception as e:  # noqa: BLE001 - any failure means not ready
            return JSONResponse({"status": "not_ready", "error": type(e).__name__}, status_code=503)
        return JSONResponse({"status": "ready"})

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        st = app.state.cache.stats
        return (
            "# TYPE m2_cache_hits_total counter\n"
            f"m2_cache_hits_total {st['hit']}\n"
            "# TYPE m2_cache_misses_total counter\n"
            f"m2_cache_misses_total {st['miss']}\n"
        )

    return app


app = create_app()
