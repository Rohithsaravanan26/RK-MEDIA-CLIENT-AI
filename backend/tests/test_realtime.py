from __future__ import annotations

from app.services.realtime import get_recent_events, publish_event


def test_realtime_badges_and_event_history(client, owner_headers):
    # Badges return real live counts
    b = client.get("/api/v1/events/badges", headers=owner_headers)
    assert b.status_code == 200
    data = b.json()
    assert "quick_send" in data and "replies" in data and "execution_mode" in data

    # Unauthorized stream rejected
    assert client.get("/api/v1/events/stream?token=invalid").status_code == 401

    # Autopilot publishes live step events
    ap = client.post("/api/v1/autopilot/run", json={"max_leads": 5, "provider": "mock"}, headers=owner_headers)
    assert ap.status_code == 200
    rec = client.get("/api/v1/events/recent", headers=owner_headers)
    assert rec.status_code == 200
    types = [e["type"] for e in rec.json()["events"]]
    assert "autopilot.step" in types
    assert "data.changed" in types

    # Workspace isolation check
    publish_event("other-ws", "secret.event", {"x": 1})
    assert all(e["type"] != "secret.event" for e in get_recent_events("default-none"))
