from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from app import db as db_module
from app.models import Workspace
from app.services.orchestrator import drain_outbox_tick
from app.services.realtime import publish_event

logger = logging.getLogger("rk.scheduler")


async def background_realtime_loop(stop_event: asyncio.Event, interval_seconds: int = 60) -> None:
    """Gentle production-safe background worker draining outbox & emitting heartbeats automatically."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            break
        except asyncio.TimeoutError:
            pass
        try:
            with db_module.SessionLocal() as db:
                ws = db.execute(select(Workspace)).scalars().first()
                if ws and not ws.global_paused:
                    res = drain_outbox_tick(db, ws, batch_size=10)
                    db.commit()
                    if res.get("processed", 0) > 0:
                        publish_event(ws.id, "outbox.processed", res)
                        publish_event(ws.id, "data.changed", {"scope": "all"})
        except Exception as exc:
            logger.warning("Background loop tick skipped: %s", exc)
