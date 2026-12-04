"""FastAPI application."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import management, auth, chat, data, devices, research, setup
from .config import get_settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("khazzan")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    if s.jwt_secret in ("change-me", "change-me-to-a-long-random-string"):
        log.warning("JWT_SECRET is the default value: set a long random secret in .env")
    sched = None
    if s.scheduler_enabled:
        from .jobs.scheduler import build_scheduler
        sched = build_scheduler()
        sched.start()
        log.info("scheduler started: %s", [j.id for j in sched.get_jobs()])
    yield
    if sched:
        sched.shutdown(wait=False)


def create_app() -> FastAPI:
    s = get_settings()
    if s.jwt_secret in ("change-me", "change-me-to-a-long-random-string") or len(s.jwt_secret) < 32:
        raise RuntimeError("A private JWT_SECRET of at least 32 characters is required before starting RBAC-enabled Khazzan")
    app = FastAPI(title="Khazzan API", version="0.1.0", lifespan=lifespan,
                  description="Rooftop water-tank monitoring: device uploads, user API, forecasts, alerts, chat.")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_list, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    for r in (management.router, devices.router, auth.router, setup.router, data.router, research.router, chat.router):
        app.include_router(r)

    @app.get("/api/v1/health", tags=["meta"])
    def health():
        return {"status": "ok"}

    return app


app = create_app()
