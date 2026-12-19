from __future__ import annotations

import hashlib
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.integrations.calendar_crm import parse_calcom_booking_webhook
from app.models import Company, Contact, DealStageHistory, PipelineDeal, PortfolioClickEvent, SuppressionEntry, Workspace
from app.security import salted_hash, verify_hmac_signature, verify_unsubscribe_token
from app.services.compliance import add_suppression
from app.services.notifications import emit_notification
from app.services.orchestrator import cancel_pending_followups_for_company, drain_outbox_tick

router = APIRouter(tags=["public-webhooks"])


@router.get("/unsubscribe/{token}", response_class=HTMLResponse)
def unsubscribe_get(token: str, db: Session = Depends(get_db)):
    ws_id, email_hash = verify_unsubscribe_token(token)
    _apply_hash_suppression(db, ws_id, email_hash)
    db.commit()
    return "<html><body style='background:#0a0b0e;color:#f4f4f5;font-family:sans-serif;padding:48px;text-align:center'><h2>Unsubscribed</h2><p>You have been permanently removed from RK Media Works outreach.</p></body></html>"


@router.post("/unsubscribe/{token}")
def unsubscribe_post(token: str, db: Session = Depends(get_db)):
    """RFC 8058 One-Click List-Unsubscribe POST endpoint."""
    ws_id, email_hash = verify_unsubscribe_token(token)
    _apply_hash_suppression(db, ws_id, email_hash)
    db.commit()
    return {"unsubscribed": True}


def _apply_hash_suppression(db: Session, workspace_id: str, email_hash: str) -> None:
    existing = db.execute(
        select(SuppressionEntry).where(
            SuppressionEntry.workspace_id == workspace_id,
            SuppressionEntry.scope == "EMAIL_HASH",
            SuppressionEntry.value_hash == email_hash,
        )
    ).scalar_one_or_none()
    if not existing:
        db.add(SuppressionEntry(workspace_id=workspace_id, scope="EMAIL_HASH", value_hash=email_hash, display_hint="*** (one-click)", reason="UNSUBSCRIBE", source="RFC8058"))
    contacts = db.execute(select(Contact).where(Contact.email_hash == email_hash)).scalars().all()
    for c in contacts:
        c.is_suppressed = True
        cancel_pending_followups_for_company(db, c.company_id, "ONE_CLICK_UNSUBSCRIBE", new_state="OPTED_OUT")
        comp = db.get(Company, c.company_id)
        if comp and comp.outreach_status != "EXISTING_CLIENT":
            comp.outreach_status = "DO_NOT_CONTACT"


@router.get("/r/{tracking_token}")
def tracked_portfolio_redirect(
    tracking_token: str,
    target: str = Query("https://rk-media-works.vercel.app/global"),
    cid: str | None = Query(None),
    request: Request = None,
    db: Session = Depends(get_db),
):
    """Logs portfolio reel clicks safely (only allows redirects to RK Media Works domain!)."""
    parsed = urlparse(target)
    allowed_hosts = {"rk-media-works.vercel.app", "drive.google.com"}
    safe_target = target if parsed.hostname in allowed_hosts else "https://rk-media-works.vercel.app/global"

    ws = db.execute(select(Workspace)).scalars().first()
    if ws:
        ua_hash = hashlib.sha256((request.headers.get("user-agent", "") if request else "").encode()).hexdigest()[:16]
        is_pricing = "pricing" in safe_target.lower()
        db.add(
            PortfolioClickEvent(
                workspace_id=ws.id,
                tracking_token=tracking_token,
                company_id=cid,
                target_url=safe_target,
                is_pricing_intent=is_pricing,
                user_agent_hash=ua_hash,
            )
        )
        db.flush()
        click_count = int(db.execute(select(func.count(PortfolioClickEvent.id)).where(PortfolioClickEvent.tracking_token == tracking_token)).scalar_one())
        if click_count == 2 or is_pricing:
            comp = db.get(Company, cid) if cid else None
            emit_notification(
                db,
                workspace_id=ws.id,
                severity="OPPORTUNITY",
                category="PORTFOLIO_INTENT",
                title=f"Repeat portfolio view ({click_count}x): {comp.display_name if comp else 'Prospect'}",
                body=f"Opened {safe_target}",
                push_telegram=True,
            )
        db.commit()
    return RedirectResponse(url=safe_target, status_code=302)


@router.post("/webhooks/calendar")
async def calendar_webhook(
    request: Request,
    x_cal_signature_256: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Cal.com Free booking webhook: halts follow-ups & moves deal to MEETING_BOOKED immediately."""
    raw = await request.body()
    secret = get_settings().calcom_webhook_secret
    if secret and not verify_hmac_signature(raw, x_cal_signature_256, secret):
        raise HTTPException(status_code=401, detail="Invalid Cal.com signature")
    payload = await request.json()
    info = parse_calcom_booking_webhook(payload)
    ws = db.execute(select(Workspace)).scalars().first()
    if ws and info["attendee_email"]:
        eh = salted_hash(info["attendee_email"])
        contact = db.execute(select(Contact).where(Contact.email_hash == eh)).scalars().first()
        if contact:
            cancel_pending_followups_for_company(db, contact.company_id, "MEETING_BOOKED", new_state="PAUSED_MEETING")
            deal = db.execute(select(PipelineDeal).where(PipelineDeal.company_id == contact.company_id)).scalars().first()
            if deal:
                old = deal.stage
                deal.stage = "MEETING_BOOKED"
                db.add(DealStageHistory(deal_id=deal.id, from_stage=old, to_stage="MEETING_BOOKED", actor_type="WEBHOOK", reason="Cal.com booking"))
            comp = db.get(Company, contact.company_id)
            emit_notification(
                db,
                workspace_id=ws.id,
                severity="OPPORTUNITY",
                category="MEETING",
                title=f"Meeting booked: {comp.display_name if comp else info['attendee_name']}",
                body=f"Scheduled {info['title']} ({info['start_time'] or 'time TBD'}). Follow-ups halted.",
                push_telegram=True,
            )
            db.commit()
    return {"ok": True}


@router.get("/webhooks/meta")
def meta_verify(hub_mode: str = Query(None, alias="hub.mode"), hub_verify_token: str = Query(None, alias="hub.verify_token"), hub_challenge: str = Query(None, alias="hub.challenge")):
    if hub_mode == "subscribe" and hub_verify_token == get_settings().meta_verify_token and get_settings().meta_verify_token:
        return int(hub_challenge) if (hub_challenge or "").isdigit() else (hub_challenge or "")
    raise HTTPException(status_code=403, detail="Meta verification failed")


@router.post("/webhooks/meta")
async def meta_webhook(request: Request, x_hub_signature_256: str | None = Header(default=None)):
    raw = await request.body()
    secret = get_settings().meta_app_secret
    if secret and not verify_hmac_signature(raw, x_hub_signature_256, secret):
        raise HTTPException(status_code=401, detail="Invalid Meta webhook signature")
    return {"received": True}


@router.post("/internal/tick")
async def internal_tick(
    request: Request,
    x_tick_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Zero-cost scheduler hook for cron-job.org (drains transactional outbox every 10-15 min)."""
    raw = await request.body()
    secret = get_settings().internal_tick_secret
    if not verify_hmac_signature(raw, x_tick_signature, secret):
        raise HTTPException(status_code=401, detail="Invalid tick HMAC signature")
    ws = db.execute(select(Workspace)).scalars().first()
    if not ws:
        return {"processed": 0}
    res = drain_outbox_tick(db, ws)
    db.commit()
    return res
