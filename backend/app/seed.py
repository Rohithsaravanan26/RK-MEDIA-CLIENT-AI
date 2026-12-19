from __future__ import annotations

from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.config import get_settings
from app.models import (
    Company,
    ConnectedAccount,
    LIAssessment,
    User,
    Workspace,
)
from app.security import hash_password
from app.services.notifications import emit_notification
from app.services.outreach_ledger import mark_company_reached
from app.services.portfolio_sync import sync_live_portfolio


def seed_initial_data(db: Session) -> Workspace:
    """Production-safe idempotent bootstrap:
    Seeds ONLY real RK Media Works data (workspace, owner account, 63 live portfolio edits,
    real existing clients Phemstar & HPDJ, integration definitions, and UK LIA template).
    ZERO fake/mock leads, drafts, deals, or emails are ever inserted.
    """
    s = get_settings()
    ws = db.execute(select(Workspace)).scalars().first()
    if ws:
        # Defensive bootstrap: if users table was dropped/reset, recreate owner from env cleanly
        existing_owner = db.execute(select(User).where(User.workspace_id == ws.id)).scalars().first()
        if not existing_owner:
            db.add(
                User(
                    workspace_id=ws.id,
                    email=s.owner_email.lower(),
                    full_name=s.owner_name,
                    password_hash=hash_password(s.owner_password),
                    role="OWNER",
                )
            )
            db.commit()
        return ws

    ws = Workspace(
        name="RK Media Works",
        tagline="Every Frame Has a Feeling.",
        execution_mode=s.execution_mode if s.execution_mode in ("SHADOW", "LIVE") else "SHADOW",
        default_price_usd=s.default_price_usd,
        physical_postal_address=s.physical_postal_address,
        portfolio_base_url=s.portfolio_base_url,
        whatsapp_number=s.whatsapp_business_number,
        instagram_handle=s.instagram_handle,
        booking_url=s.calcom_booking_url,
        recontact_cooldown_days=s.recontact_cooldown_days,
        daily_api_budget_usd=s.daily_api_budget_usd,
        pricing_packages_json={
            "usd": [
                {"name": "Basic Edit", "price": 75, "unit": "/edit", "turnaround": "24-48 hrs", "revisions": 1},
                {"name": "Fast & Retention", "price": 90, "unit": "/edit", "turnaround": "48 hrs", "revisions": 2},
                {"name": "Viral 5-Pack Bundle", "price": 375, "unit": "5 edits ($75/ea)", "turnaround": "Priority 48 hrs", "revisions": 2},
                {"name": "Creator 10-Pack", "price": 690, "unit": "10 edits ($69/ea)", "turnaround": "Priority queue", "revisions": 2},
                {"name": "Monthly Partner", "price": 1199, "unit": "/month (16 cuts + 1 hero)", "turnaround": "24-48 hrs", "revisions": "Unlimited tweaks"},
            ],
            "inr": {"starter": 1500, "five_pack": 6500, "monthly": 14999},
        },
        supported_currencies_json={"US": "USD", "UK": "GBP", "CA": "CAD", "AU": "AUD", "AE": "AED", "EU": "EUR"},
    )
    db.add(ws)
    db.flush()

    owner = User(
        workspace_id=ws.id,
        email=s.owner_email.lower(),
        full_name=s.owner_name,
        password_hash=hash_password(s.owner_password),
        role="OWNER",
    )
    db.add(owner)
    db.flush()

    # Sync all 63 real RK Media Works portfolio edits across 10 genres (live first, verified snapshot fallback)
    sync_live_portfolio(db, ws.id, live_fetch=True)

    # Lock real existing clients permanently so they are NEVER cold-pitched
    for cname, city, ccode, ig, note in [
        ("Phemstar Event Productions", "DMV, USA", "US", "phemstarevents", "Existing US client reference — permanently blocked from cold outreach."),
        ("HPDJ Events", "India", "IN", "hpdjevents", "Portfolio featured client (HPDJ Events 1) — permanently blocked from cold outreach."),
    ]:
        existing_client = Company(
            workspace_id=ws.id,
            legal_name=cname,
            display_name=cname,
            primary_industry="Event Production",
            country_code=ccode,
            city=city,
            instagram_handle=ig,
            source_attribution="existing_client_seed",
            status="SUPPRESSED",
            outreach_status="EXISTING_CLIENT",
            notes=note,
        )
        db.add(existing_client)
        db.flush()
        mark_company_reached(
            db,
            workspace_id=ws.id,
            company=existing_client,
            channel="MANUAL_IMPORT",
            source="CLIENT_SEED",
            new_status="EXISTING_CLIENT",
            outcome="REPLIED",
            notes=note,
            actor_id="seed",
        )

    # Seed ONLY real integration slots (no fake mock emails!)
    db.add_all([
        ConnectedAccount(
            workspace_id=ws.id,
            provider="youtube",
            account_identifier="YouTube Data API v3 (10k units/day free)",
            status="ACTIVE" if s.youtube_api_key else "PAUSED",
            daily_quota_limit=s.youtube_daily_quota_limit,
            hourly_quota_limit=1000,
        ),
        ConnectedAccount(
            workspace_id=ws.id,
            provider="osm",
            account_identifier="OpenStreetMap Overpass API ($0 live discovery)",
            status="ACTIVE" if s.enable_osm_discovery else "PAUSED",
            daily_quota_limit=500,
            hourly_quota_limit=50,
        ),
        ConnectedAccount(
            workspace_id=ws.id,
            provider="telegram",
            account_identifier="Telegram Bot Hot-Lead Alerts",
            status="ACTIVE" if (s.telegram_bot_token and s.telegram_owner_chat_id) else "PAUSED",
            daily_quota_limit=1000,
            hourly_quota_limit=60,
        ),
        ConnectedAccount(
            workspace_id=ws.id,
            provider="meta",
            account_identifier=f"@{s.instagram_handle} (Reactive 24h Window ONLY)",
            status="ACTIVE" if s.meta_page_access_token else "PAUSED",
            daily_quota_limit=200,
            hourly_quota_limit=30,
        ),
    ])

    # UK Corporate LIA baseline template
    db.add(
        LIAssessment(
            workspace_id=ws.id,
            title="B2B Post-Production Services — UK Corporate Event Agencies",
            country_codes_json=["UK"],
            purpose="Offer relevant short-form event video editing services to corporate event production businesses.",
            necessity_analysis="Direct B2B communication to conspicuously published business inquiries is proportionate and minimal.",
            balancing_test="Limited volume, strict relevance, instant RFC 8058 unsubscribe, corporate-only scope (no sole traders).",
            safeguards="Salted SHA-256 suppression retention, 90-day cooldown, zero automated Instagram/WhatsApp cold DMs.",
            approved_by_user_id=owner.id,
        )
    )

    emit_notification(
        db,
        workspace_id=ws.id,
        severity="INFO",
        category="SYSTEM",
        title="RK Media Works Engine Live & Ready",
        body="All 63 real portfolio cuts indexed and Phemstar/HPDJ locked. Connect Gmail OAuth in Setup & Tools → Connections, then click Run Autopilot Now to discover real event companies.",
    )
    record_audit(
        db,
        workspace_id=ws.id,
        action="WORKSPACE_INITIALIZED_PRODUCTION",
        resource_type="workspace",
        resource_id=ws.id,
        metadata={"mode": ws.execution_mode, "seed_type": "real_only"},
    )
    db.commit()
    return ws
