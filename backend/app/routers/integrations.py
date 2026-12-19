from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.config import get_settings
from app.db import get_db
from app.integrations.telegram import send_telegram_alert
from app.models import ConnectedAccount, User
from app.schemas import IntegrationConnectRequest
from app.security import encrypt_secret, get_current_user, require_roles

router = APIRouter(prefix="/integrations", tags=["integrations"])

GMAIL_SCOPES = "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/gmail.readonly"


@router.get("/gmail/oauth/start")
def gmail_oauth_start(user: User = Depends(require_roles("OWNER", "ADMIN"))):
    s = get_settings()
    if not s.google_oauth_client_id or not s.google_oauth_client_secret:
        raise HTTPException(status_code=400, detail="Google OAuth client ID/secret not configured in .env")
    state = jwt.encode(
        {"sub": "gmail_oauth", "uid": user.id, "wid": user.workspace_id},
        s.secret_key,
        algorithm="HS256",
    )
    params = urlencode({
        "client_id": s.google_oauth_client_id,
        "redirect_uri": s.google_oauth_redirect_uri,
        "response_type": "code",
        "scope": GMAIL_SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })
    return {"auth_url": f"https://accounts.google.com/o/oauth2/v2/auth?{params}"}


@router.get("/gmail/oauth/callback")
def gmail_oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
):
    s = get_settings()
    try:
        data = jwt.decode(state, s.secret_key, algorithms=["HS256"])
        if data.get("sub") != "gmail_oauth":
            raise ValueError("Bad state")
        workspace_id = str(data["wid"])
        user_id = str(data["uid"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid OAuth state") from exc

    with httpx.Client(timeout=15.0) as client:
        tok_r = client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": s.google_oauth_client_id,
                "client_secret": s.google_oauth_client_secret,
                "redirect_uri": s.google_oauth_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if tok_r.status_code != 200:
            raise HTTPException(status_code=400, detail=f"Token exchange failed: {tok_r.text[:200]}")
        tokens = tok_r.json()
        prof_r = client.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/profile",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        email_addr = prof_r.json().get("emailAddress", "gmail-connected@gmail.com") if prof_r.status_code == 200 else "gmail-connected@gmail.com"

    encrypted = encrypt_secret(json.dumps(tokens))
    acct = db.execute(
        select(ConnectedAccount).where(
            ConnectedAccount.workspace_id == workspace_id,
            ConnectedAccount.provider == "gmail",
            ConnectedAccount.account_identifier == email_addr,
        )
    ).scalar_one_or_none()
    if not acct:
        # Remove placeholder mock gmail entry cleanly or create new active entry
        acct = ConnectedAccount(
            workspace_id=workspace_id,
            provider="gmail",
            account_identifier=email_addr,
            sending_domain=email_addr.split("@", 1)[1] if "@" in email_addr else None,
            daily_quota_limit=s.gmail_default_daily_cap,
            hourly_quota_limit=6,
            warmup_day=1,
            status="WARMING",
            encrypted_credentials=encrypted,
            scopes_json=GMAIL_SCOPES.split(),
            last_health_check_at=datetime.now(timezone.utc),
        )
        db.add(acct)
    else:
        acct.encrypted_credentials = encrypted
        acct.status = "WARMING"
        acct.last_health_check_at = datetime.now(timezone.utc)
    db.flush()
    record_audit(
        db,
        workspace_id=workspace_id,
        actor_type="USER",
        actor_id=user_id,
        action="GMAIL_OAUTH_CONNECTED",
        resource_type="connected_account",
        resource_id=acct.id,
        metadata={"email": email_addr},
    )
    db.commit()
    return RedirectResponse(url=f"{s.frontend_url.rstrip('/')}/integrations?connected=gmail")


@router.get("")
def list_integrations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(ConnectedAccount).where(ConnectedAccount.workspace_id == user.workspace_id)).scalars().all()
    return [
        {
            "id": a.id,
            "provider": a.provider,
            "account_identifier": a.account_identifier,
            "sending_domain": a.sending_domain,
            "status": a.status,
            "daily_quota_limit": a.daily_quota_limit,
            "hourly_quota_limit": a.hourly_quota_limit,
            "warmup_day": a.warmup_day,
            "bounce_rate_7d": a.bounce_rate_7d,
            "complaint_rate_7d": a.complaint_rate_7d,
            "dns_health": a.dns_health_json,
            "has_encrypted_credentials": bool(a.encrypted_credentials),
            "last_health_check_at": a.last_health_check_at.isoformat() if a.last_health_check_at else None,
        }
        for a in rows
    ]


@router.post("/connect")
def connect_integration(body: IntegrationConnectRequest, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    encrypted = encrypt_secret(json.dumps(body.credentials_json)) if body.credentials_json else None
    existing = db.execute(
        select(ConnectedAccount).where(
            ConnectedAccount.workspace_id == user.workspace_id,
            ConnectedAccount.provider == body.provider,
            ConnectedAccount.account_identifier == body.account_identifier,
        )
    ).scalar_one_or_none()
    if existing:
        existing.encrypted_credentials = encrypted or existing.encrypted_credentials
        existing.daily_quota_limit = body.daily_quota_limit
        existing.status = "ACTIVE"
        acct = existing
    else:
        acct = ConnectedAccount(
            workspace_id=user.workspace_id,
            provider=body.provider,
            account_identifier=body.account_identifier,
            sending_domain=body.sending_domain,
            daily_quota_limit=body.daily_quota_limit,
            encrypted_credentials=encrypted,
            status="ACTIVE",
        )
        db.add(acct)
    db.flush()
    record_audit(db, workspace_id=user.workspace_id, actor_type="USER", actor_id=user.id, action="INTEGRATION_CONNECTED", resource_type="connected_account", resource_id=acct.id, metadata={"provider": body.provider})
    db.commit()
    return {"id": acct.id, "provider": acct.provider, "status": acct.status}


@router.post("/{account_id}/pause")
def toggle_pause(account_id: str, pause: bool = True, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    acct = db.get(ConnectedAccount, account_id)
    if not acct or acct.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Integration not found")
    acct.status = "PAUSED" if pause else "ACTIVE"
    db.commit()
    return {"id": acct.id, "status": acct.status}


@router.post("/telegram/test")
def test_telegram(user: User = Depends(require_roles("OWNER", "ADMIN"))):
    ok, msg = send_telegram_alert("RK Media Works Test Alert", "Telegram hot-lead notifications are wired correctly!")
    return {"ok": ok, "detail": msg}


@router.post("/gmail/sync-replies")
def sync_gmail_replies(user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    """Polls connected Gmail mailbox for real replies from known leads and runs Reply Intelligence."""
    import re

    from app.integrations.gmail import ensure_fresh_gmail_token, fetch_recent_gmail_inbox_messages
    from app.models import Company, Contact, Message, Workspace
    from app.services.orchestrator import process_inbound_reply
    from app.services.realtime import publish_event

    acct = db.execute(
        select(ConnectedAccount).where(
            ConnectedAccount.workspace_id == user.workspace_id,
            ConnectedAccount.provider == "gmail",
            ConnectedAccount.encrypted_credentials.is_not(None),
        )
    ).scalars().first()
    if not acct:
        raise HTTPException(status_code=400, detail="Connect Gmail OAuth first to sync real replies.")

    token, _changed = ensure_fresh_gmail_token(acct)
    if not token:
        raise HTTPException(status_code=400, detail="Gmail token expired — click Connect Gmail OAuth again.")

    ws = db.get(Workspace, user.workspace_id)
    msgs = fetch_recent_gmail_inbox_messages(token, max_results=20)
    matched = 0
    for m in msgs:
        ext_id = f"gmail-in-{m['id']}"
        if db.execute(select(Message).where(Message.external_message_id == ext_id)).scalar_one_or_none():
            continue
        em = re.search(r"([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", m.get("from", ""))
        if not em:
            continue
        sender_email = em.group(1).lower()
        contact = db.execute(select(Contact).where(Contact.email_normalized == sender_email)).scalars().first()
        if not contact:
            continue
        comp = db.get(Company, contact.company_id)
        if not comp or comp.workspace_id != ws.id:
            continue
        process_inbound_reply(
            db,
            ws,
            company=comp,
            from_email=sender_email,
            subject=m.get("subject", ""),
            body_text=m.get("body", ""),
            channel="EMAIL",
        )
        matched += 1
    db.commit()
    if matched > 0:
        publish_event(ws.id, "data.changed", {"scope": "inbox", "synced": matched})
    return {"checked": len(msgs), "new_lead_replies": matched}
