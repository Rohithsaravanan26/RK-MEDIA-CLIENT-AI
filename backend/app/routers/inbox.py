from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Company, Message, Thread, User, Workspace
from app.schemas import ReplySimulateRequest, ThreadReclassifyRequest, ThreadReplyRequest
from app.security import get_current_user, require_roles
from app.services.orchestrator import process_inbound_reply
from app.services.realtime import publish_event

router = APIRouter(prefix="/inbox", tags=["inbox"])


@router.get("/threads")
def list_threads(classification: str | None = Query(None), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Thread).where(Thread.workspace_id == user.workspace_id)
    if classification:
        stmt = stmt.where(Thread.latest_classification == classification)
    rows = db.execute(stmt.order_by(desc(Thread.last_message_at)).limit(100)).scalars().all()
    out = []
    for t in rows:
        comp = db.get(Company, t.company_id)
        out.append({
            "id": t.id,
            "company_id": t.company_id,
            "company_name": comp.display_name if comp else "",
            "channel": t.channel,
            "subject": t.subject,
            "latest_classification": t.latest_classification,
            "sentiment_score": t.sentiment_score,
            "suggested_reply": t.suggested_reply,
            "requires_owner_action": t.requires_owner_action,
            "unread_count": t.unread_count,
            "last_message_at": t.last_message_at.isoformat() if t.last_message_at else None,
            "message_count": len(t.messages),
        })
    return out


@router.get("/threads/{thread_id}")
def get_thread(thread_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = db.get(Thread, thread_id)
    if not t or t.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Thread not found")
    comp = db.get(Company, t.company_id)
    return {
        "id": t.id,
        "company_name": comp.display_name if comp else "",
        "subject": t.subject,
        "latest_classification": t.latest_classification,
        "suggested_reply": t.suggested_reply,
        "requires_owner_action": t.requires_owner_action,
        "messages": [
            {
                "id": m.id,
                "direction": m.direction,
                "from_addr": m.from_addr,
                "to_addr": m.to_addr,
                "subject": m.subject,
                "body_text": m.body_text,
                "sent_at": m.sent_at.isoformat() if m.sent_at else None,
            }
            for m in t.messages
        ],
    }


@router.post("/simulate-reply")
def simulate_reply(body: ReplySimulateRequest, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    comp = db.get(Company, body.company_id)
    if not comp or comp.workspace_id != ws.id:
        raise HTTPException(status_code=404, detail="Company not found")
    res = process_inbound_reply(db, ws, company=comp, from_email=body.from_email, subject=body.subject, body_text=body.body_text, channel=body.channel)
    db.commit()
    publish_event(user.workspace_id, "reply.received", {"company": comp.display_name, "classification": res["classification"], "thread_id": res["thread_id"]})
    publish_event(user.workspace_id, "data.changed", {"scope": "inbox"})
    return res


@router.post("/threads/{thread_id}/reply")
def reply_to_thread(thread_id: str, body: ThreadReplyRequest, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    t = db.get(Thread, thread_id)
    if not t or t.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Thread not found")
    db.add(
        Message(
            thread_id=t.id,
            direction="OUTBOUND",
            channel=t.channel,
            from_addr="owner@rkmediaworks",
            to_addr="prospect",
            subject=body.subject or f"Re: {t.subject}",
            body_text=body.body_text,
            delivery_status="SENT",
        )
    )
    t.requires_owner_action = False
    t.unread_count = 0
    t.last_message_at = datetime.now(timezone.utc)
    db.commit()
    publish_event(user.workspace_id, "data.changed", {"scope": "inbox", "thread_id": t.id})
    return {"thread_id": t.id, "sent": True}


@router.post("/threads/{thread_id}/reclassify")
def reclassify_thread(thread_id: str, body: ThreadReclassifyRequest, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    t = db.get(Thread, thread_id)
    if not t or t.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Thread not found")
    t.latest_classification = body.classification.upper()
    db.commit()
    return {"thread_id": t.id, "latest_classification": t.latest_classification}
