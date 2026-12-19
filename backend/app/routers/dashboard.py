from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ApprovalRequest, AssistedActionQueue, Notification, PortfolioAsset, User
from app.security import get_current_user
from app.services.analytics import compute_funnel_and_overview

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/overview")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = compute_funnel_and_overview(db, user.workspace_id)
    pending_approvals = int(
        db.execute(
            select(func.count(ApprovalRequest.id)).where(
                ApprovalRequest.workspace_id == user.workspace_id,
                ApprovalRequest.status == "PENDING",
            )
        ).scalar_one()
    )
    pending_assisted = int(
        db.execute(
            select(func.count(AssistedActionQueue.id)).where(
                AssistedActionQueue.workspace_id == user.workspace_id,
                AssistedActionQueue.status == "PENDING",
            )
        ).scalar_one()
    )
    portfolio_count = int(
        db.execute(select(func.count(PortfolioAsset.id)).where(PortfolioAsset.workspace_id == user.workspace_id)).scalar_one()
    )
    alerts = db.execute(
        select(Notification).where(Notification.workspace_id == user.workspace_id).order_by(desc(Notification.created_at)).limit(6)
    ).scalars().all()
    return {
        **data,
        "pending_approvals": pending_approvals,
        "pending_assisted_actions": pending_assisted,
        "portfolio_assets_count": portfolio_count,
        "recent_notifications": [
            {
                "id": n.id,
                "severity": n.severity,
                "category": n.category,
                "title": n.title,
                "body": n.body,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in alerts
        ],
    }
