from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.security import get_current_user
from app.services.analytics import compute_funnel_and_overview

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/summary")
def analytics_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return compute_funnel_and_overview(db, user.workspace_id)
