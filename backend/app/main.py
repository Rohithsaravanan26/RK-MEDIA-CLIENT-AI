from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app import db as db_module
from app.routers import (
    analytics,
    auth,
    autopilot,
    campaigns,
    compliance,
    dashboard,
    discovery,
    inbox,
    integrations,
    leads,
    notifications,
    pipeline,
    public_webhooks,
    realtime as realtime_router,
    research_drafts,
    settings as settings_router,
)
from app.seed import seed_initial_data
from app.services.scheduler import background_realtime_loop


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db_module.init_db()
    with db_module.SessionLocal() as db:
        seed_initial_data(db)
    stop_event = asyncio.Event()
    task = asyncio.create_task(background_realtime_loop(stop_event, interval_seconds=60))
    try:
        yield
    finally:
        stop_event.set()
        try:
            await asyncio.wait_for(task, timeout=2.0)
        except Exception:
            task.cancel()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title=s.app_name,
        version="1.0.0",
        description="Autonomous B2B client acquisition engine for RK Media Works ($0/mo compliance-first stack).",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/")
    def root():
        return {"service": "rk-media-engine-api", "status": "ok", "mode": s.execution_mode, "health": "/health", "docs": "/docs"}

    @app.get("/health")
    def health():
        return {"status": "ok", "mode": s.execution_mode, "service": "rk-media-engine-api"}

    api_prefix = "/api/v1"
    for r in (
        auth.router,
        autopilot.router,
        realtime_router.router,
        dashboard.router,
        discovery.router,
        leads.router,
        research_drafts.router,
        campaigns.router,
        inbox.router,
        pipeline.router,
        analytics.router,
        compliance.router,
        integrations.router,
        notifications.router,
        settings_router.router,
    ):
        app.include_router(r, prefix=api_prefix)

    # Public routes (unsubscribe, portfolio tracking redirects, webhooks, signed cron tick)
    app.include_router(public_webhooks.router)
    return app


app = create_app()
