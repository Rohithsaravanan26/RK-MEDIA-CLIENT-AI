from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import deque
from typing import Any

# Thread-safe in-memory real-time broadcast hub for SSE clients + recent event log
_lock = threading.Lock()
_subscribers: list[tuple[str, asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = []
_recent_events: deque[dict[str, Any]] = deque(maxlen=40)


def publish_event(workspace_id: str, event_type: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Broadcasts a real-time event to every connected browser tab for this workspace (thread-safe)."""
    evt = {
        "id": f"{int(time.time() * 1000)}",
        "workspace_id": workspace_id,
        "type": event_type,
        "data": data or {},
        "ts": time.time(),
    }
    with _lock:
        _recent_events.append(evt)
        dead: list[tuple[str, asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = []
        for item in _subscribers:
            wid, loop, queue = item
            if wid != workspace_id:
                continue
            try:
                def _put(q=queue, e=evt):
                    if q.full():
                        try:
                            q.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    try:
                        q.put_nowait(e)
                    except asyncio.QueueFull:
                        pass

                loop.call_soon_threadsafe(_put)
            except Exception:
                dead.append(item)
        for d in dead:
            if d in _subscribers:
                _subscribers.remove(d)
    return evt


async def subscribe(workspace_id: str) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
    with _lock:
        _subscribers.append((workspace_id, loop, queue))
    return loop, queue


def unsubscribe(workspace_id: str, loop: asyncio.AbstractEventLoop, queue: asyncio.Queue[dict[str, Any]]) -> None:
    with _lock:
        try:
            _subscribers.remove((workspace_id, loop, queue))
        except ValueError:
            pass


def get_recent_events(workspace_id: str, limit: int = 15) -> list[dict[str, Any]]:
    with _lock:
        return [e for e in list(_recent_events) if e["workspace_id"] == workspace_id][-limit:]


def subscriber_count() -> int:
    with _lock:
        return len(_subscribers)


def format_sse(evt: dict[str, Any]) -> str:
    return f"event: {evt['type']}\ndata: {json.dumps(evt)}\n\n"
