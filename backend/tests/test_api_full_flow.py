from __future__ import annotations

import hashlib
import hmac

from app.config import get_settings


def test_full_api_smoke_flow(client, owner_headers):
    # Health
    assert client.get("/health").status_code == 200

    # Overview has 63 real portfolio items & seeded leads
    ov = client.get("/api/v1/dashboard/overview", headers=owner_headers)
    assert ov.status_code == 200
    assert ov.json()["portfolio_assets_count"] == 63
    assert ov.json()["funnel"]["existing_clients"] >= 2

    # Unauthenticated blocked
    assert client.get("/api/v1/leads").status_code == 401

    # Leads & mark reached
    leads = client.get("/api/v1/leads", headers=owner_headers).json()
    assert len(leads) >= 5
    target = next(l for l in leads if l["outreach_status"] == "NEVER_CONTACTED")
    mr = client.post(
        f"/api/v1/leads/{target['id']}/mark-reached",
        json={"channel": "INSTAGRAM_ASSISTED", "status": "ALREADY_REACHED", "notes": "Sent DM manually"},
        headers=owner_headers,
    )
    assert mr.status_code == 200 and mr.json()["outreach_status"] == "ALREADY_REACHED"

    # Simulated positive reply triggers opportunity notification
    sim = client.post(
        "/api/v1/inbox/simulate-reply",
        json={"company_id": target["id"], "from_email": target["contacts"][0]["email_normalized"], "subject": "Re: reels", "body_text": "Interested! Can you share pricing for a 5-pack?"},
        headers=owner_headers,
    )
    assert sim.status_code == 200 and sim.json()["classification"] == "PRICING_REQUEST"

    # Portfolio click tracking safely redirects to RK domain and blocks arbitrary open redirects
    redir = client.get(
        f"/r/tok-test-1?target=https://rk-media-works.vercel.app/global/work?category=event-edits&cid={target['id']}",
        follow_redirects=False,
    )
    assert redir.status_code == 302
    assert redir.headers["location"].startswith("https://rk-media-works.vercel.app/")

    evil = client.get("/r/tok-evil?target=https://evil-phish.example/", follow_redirects=False)
    assert evil.status_code == 302
    assert evil.headers["location"] == "https://rk-media-works.vercel.app/global"

    # Compliance audit chain valid
    audit = client.get("/api/v1/compliance/audit-logs", headers=owner_headers).json()
    assert audit["chain_valid"] is True

    # Signed internal tick endpoint rejects bad signature and accepts valid HMAC
    assert client.post("/internal/tick", content=b"{}", headers={"X-Tick-Signature": "bad"}).status_code == 401
    secret = get_settings().internal_tick_secret
    sig = hmac.new(secret.encode(), b"{}", hashlib.sha256).hexdigest()
    assert client.post("/internal/tick", content=b"{}", headers={"X-Tick-Signature": f"sha256={sig}"}).status_code == 200
