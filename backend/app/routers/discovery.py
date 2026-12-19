from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import DiscoveryJob, User, Workspace
from app.schemas import DiscoveryJobRequest
from app.security import get_current_user, require_roles
from app.services.discovery import run_discovery_job

router = APIRouter(prefix="/discovery", tags=["discovery"])


@router.get("/jobs")
def list_jobs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(DiscoveryJob).where(DiscoveryJob.workspace_id == user.workspace_id).order_by(desc(DiscoveryJob.started_at)).limit(50)
    ).scalars().all()
    return [
        {
            "id": j.id,
            "provider": j.provider,
            "filters": j.filters_json,
            "status": j.status,
            "items_found": j.items_found,
            "items_created": j.items_created,
            "items_deduped": j.items_deduped,
            "items_already_reached": j.items_already_reached,
            "actual_cost_usd": j.actual_cost_usd,
            "error_message": j.error_message,
            "started_at": j.started_at.isoformat() if j.started_at else None,
            "completed_at": j.completed_at.isoformat() if j.completed_at else None,
        }
        for j in rows
    ]


@router.post("/jobs")
def create_job(
    body: DiscoveryJobRequest,
    user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
):
    ws = db.get(Workspace, user.workspace_id)
    try:
        job = run_discovery_job(
            db,
            ws,
            countries=body.countries,
            cities=body.cities,
            industries=body.industries,
            provider=body.provider,
            max_results=body.max_results,
            actor_id=user.id,
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=502, detail=f"Discovery failed: {exc}") from exc
    return {
        "id": job.id,
        "status": job.status,
        "items_found": job.items_found,
        "items_created": job.items_created,
        "items_deduped": job.items_deduped,
        "items_already_reached": job.items_already_reached,
        "actual_cost_usd": job.actual_cost_usd,
    }
