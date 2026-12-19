from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import AssistedActionQueue, MessageDraft, Thread, User, Workspace
from app.security import decode_token, get_current_user
from app.services.realtime import format_sse, get_recent_events, subscriber_count, subscribe, unsubscribe

router = APIRouter(prefix="/events", tags=["realtime"])


def _resolve_user_from_token(token: str | None, db: Session) -> User:
    if not token:
        raise HTTPException(status_code=401, detail="Missing token")
    data = decode_token(token, expected_type="access")
    user = db.get(User, data["sub"])
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid user")
    return user


@router.get("/badges")
def nav_badges(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Lightweight live badge counts for sidebar & mobile bottom navigation."""
    wid = user.workspace_id
    ws = db.get(Workspace, wid)
    quick_social = int(
        db.execute(
            select(func.count(AssistedActionQueue.id)).where(
                AssistedActionQueue.workspace_id == wid,
                AssistedActionQueue.status == "PENDING",
            )
        ).scalar_one()
    )
    quick_emails = int(
        db.execute(
            select(func.count(MessageDraft.id)).where(
                MessageDraft.workspace_id == wid,
                MessageDraft.channel == "EMAIL",
                MessageDraft.validation_status.in_(["PASSED", "PENDING", "APPROVED"]),
            )
        ).scalar_one()
    )
    hot_replies = int(
        db.execute(
            select(func.count(Thread.id)).where(
                Thread.workspace_id == wid,
                Thread.requires_owner_action.is_(True),
            )
        ).scalar_one()
    )
    return {
        "quick_send": quick_social + quick_emails,
        "quick_social": quick_social,
        "quick_emails": quick_emails,
        "replies": hot_replies,
        "execution_mode": ws.execution_mode if ws else "SHADOW",
        "global_paused": ws.global_paused if ws else False,
        "live_clients": subscriber_count(),
    }


@router.get("/recent")
def recent_events(user: User = Depends(get_current_user)):
    return {"events": get_recent_events(user.workspace_id)}


@router.get("/stream")
async def event_stream(token: str = Query(...), db: Session = Depends(get_db)):
    """Real-time Server-Sent Events stream with 15s keep-alive heartbeats."""
    user = _resolve_user_from_token(token, db)
    workspace_id = user.workspace_id

    async def gen():
        loop, queue = await subscribe(workspace_id)
        try:
            yield format_sse({"type": "connected", "data": {"workspace_id": workspace_id}, "id": "0"})
            while True:
                try:
                    evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield format_sse(evt)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            unsubscribe(workspace_id, loop, queue)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
