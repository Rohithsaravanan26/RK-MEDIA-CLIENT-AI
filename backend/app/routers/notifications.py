from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ApprovalRequest, Notification, User
from app.schemas import ApprovalDecisionRequest
from app.security import get_current_user, require_roles

router = APIRouter(tags=["notifications-approvals"])


@router.get("/notifications")
def list_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Notification).where(Notification.workspace_id == user.workspace_id).order_by(desc(Notification.created_at)).limit(80)
    ).scalars().all()
    return [
        {
            "id": n.id,
            "severity": n.severity,
            "category": n.category,
            "title": n.title,
            "body": n.body,
            "is_read": n.is_read,
            "dispatched_channels": n.dispatched_channels_json,
            "created_at": n.created_at.isoformat() if n.created_at else None,
        }
        for n in rows
    ]


@router.post("/notifications/{notif_id}/read")
def mark_read(notif_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, notif_id)
    if not n or n.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Notification not found")
    n.is_read = True
    db.commit()
    return {"id": n.id, "is_read": True}


@router.get("/approvals")
def list_approvals(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(ApprovalRequest).where(ApprovalRequest.workspace_id == user.workspace_id).order_by(ApprovalRequest.status.asc(), desc(ApprovalRequest.created_at)).limit(50)
    ).scalars().all()
    return [
        {
            "id": r.id,
            "request_type": r.request_type,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "summary": r.summary,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/approvals/{req_id}/decide")
def decide_approval(req_id: str, body: ApprovalDecisionRequest, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    r = db.get(ApprovalRequest, req_id)
    if not r or r.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Approval request not found")
    r.status = body.decision
    r.notes = body.notes
    r.decided_by_user_id = user.id
    r.decided_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": r.id, "status": r.status}
