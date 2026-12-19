from __future__ import annotations


def test_today_feed_autopilot_and_safe_batch(client, owner_headers):
    # 1. Today feed returns calm summary & 4 KPIs
    t = client.get("/api/v1/dashboard/today", headers=owner_headers)
    assert t.status_code == 200
    data = t.json()
    assert "metrics" in data and "needs_you_today" in data and "auto_completed" in data
    assert len(data["auto_completed"]) >= 2

    # 2. One-click Autopilot runs cleanly and reports plain-English summary
    ap = client.post("/api/v1/autopilot/run", json={"max_leads": 10, "provider": "mock"}, headers=owner_headers)
    assert ap.status_code == 200, ap.text
    assert "summary" in ap.json()

    # 3. Safe batch approve only approves compliant ALLOW emails (keeps strict EU/AE for manual look)
    batch = client.post("/api/v1/drafts/approve-safe-batch?send_now=true", headers=owner_headers)
    assert batch.status_code == 200, batch.text
    b = batch.json()
    assert b["approved"] >= 1
    assert b["kept_for_manual_check"] >= 1  # DE/AE/UK without LIA held back safely!
