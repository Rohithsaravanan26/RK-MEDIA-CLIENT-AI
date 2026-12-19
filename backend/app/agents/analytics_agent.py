from __future__ import annotations

from typing import Any


def generate_weekly_insights(funnel: dict[str, Any], channels: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Generates actionable optimization recommendations from real SQL funnel metrics."""
    insights: list[dict[str, str]] = []
    reached = funnel.get("reached", 0)
    replied = funnel.get("replied", 0)
    positive = funnel.get("positive", 0)
    reply_rate = (replied / reached * 100) if reached else 0.0

    if reached == 0:
        insights.append({
            "type": "LAUNCH",
            "title": "Run first SHADOW discovery & draft batch",
            "detail": "Seed 20–30 event production companies in US/UK, verify contacts, and approve drafts in SHADOW mode before going LIVE.",
        })
        return insights

    if reply_rate < 4.0 and reached >= 10:
        insights.append({
            "type": "COPY_TEST",
            "title": "Test the '15s Free Hook Audit' offer angle",
            "detail": f"Current reply rate is {reply_rate:.1f}%. On Tier-A (85+) leads, offering a watermarked 15s vertical re-cut typically lifts positive replies.",
        })
    else:
        insights.append({
            "type": "MOMENTUM",
            "title": f"Healthy engagement ({reply_rate:.1f}% reply rate)",
            "detail": f"{positive} positive opportunity(ies) detected from {reached} reached companies. Double down on top-converting verticals.",
        })

    for ch in channels:
        if ch.get("channel") in ("INSTAGRAM_ASSISTED", "WHATSAPP_ASSISTED") and ch.get("count", 0) > 0:
            insights.append({
                "type": "CHANNEL",
                "title": f"Keep using {ch['channel']} co-pilot for Tier-A leads",
                "detail": "Cross-channel touches logged into outreach_ledger prevent double-pinging while increasing visibility safely at $0.",
            })
            break

    insights.append({
        "type": "PORTFOLIO",
        "title": "Fix live calculator mismatch on rk-media-works.vercel.app/global",
        "detail": "Align the Viral 5-Pack ($375) card with the Instant Bundle Calculator ($380) and feature Phemstar Event Productions (DMV, USA) as social proof.",
    })
    return insights
