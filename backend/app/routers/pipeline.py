from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Company, DealStageHistory, PipelineDeal, User
from app.schemas import DealCreateRequest, DealStageRequest
from app.security import get_current_user, require_roles
from app.services.realtime import publish_event

router = APIRouter(prefix="/pipeline", tags=["pipeline"])

VALID_STAGES = {"DISCOVERED", "QUALIFIED", "CONTACTED", "INTERESTED", "MEETING_BOOKED", "PROPOSAL_SENT", "WON", "LOST"}


@router.get("/deals")
def list_deals(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(PipelineDeal).where(PipelineDeal.workspace_id == user.workspace_id).order_by(desc(PipelineDeal.updated_at))).scalars().all()
    out = []
    for d in rows:
        comp = db.get(Company, d.company_id)
        out.append({
            "id": d.id,
            "company_id": d.company_id,
            "company_name": comp.display_name if comp else "",
            "country_code": comp.country_code if comp else "",
            "title": d.title,
            "stage": d.stage,
            "video_volume_estimate": d.video_volume_estimate,
            "estimated_monthly_value_usd": d.estimated_monthly_value_usd,
            "package_name": d.package_name,
            "meeting_at": d.meeting_at.isoformat() if d.meeting_at else None,
            "owner_notes": d.owner_notes,
            "updated_at": d.updated_at.isoformat() if d.updated_at else None,
        })
    return out


@router.post("/deals")
def create_deal(body: DealCreateRequest, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    if body.stage not in VALID_STAGES:
        raise HTTPException(status_code=400, detail="Invalid stage")
    d = PipelineDeal(
        workspace_id=user.workspace_id,
        company_id=body.company_id,
        title=body.title,
        stage=body.stage,
        video_volume_estimate=body.video_volume_estimate,
        estimated_monthly_value_usd=body.estimated_monthly_value_usd,
        package_name=body.package_name,
        owner_notes=body.owner_notes,
    )
    db.add(d)
    db.flush()
    db.add(DealStageHistory(deal_id=d.id, from_stage=None, to_stage=body.stage, actor_type="USER", actor_id=user.id, reason="Manual deal created"))
    db.commit()
    return {"id": d.id, "stage": d.stage}


@router.patch("/deals/{deal_id}/stage")
def update_stage(deal_id: str, body: DealStageRequest, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    stage = body.stage.upper()
    if stage not in VALID_STAGES:
        raise HTTPException(status_code=400, detail="Invalid stage")
    d = db.get(PipelineDeal, deal_id)
    if not d or d.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Deal not found")
    old = d.stage
    d.stage = stage
    db.add(DealStageHistory(deal_id=d.id, from_stage=old, to_stage=stage, actor_type="USER", actor_id=user.id, reason=body.reason))
    if stage == "WON":
        comp = db.get(Company, d.company_id)
        if comp:
            comp.outreach_status = "EXISTING_CLIENT"
    db.commit()
    publish_event(user.workspace_id, "deal.updated", {"deal_id": d.id, "stage": stage})
    publish_event(user.workspace_id, "data.changed", {"scope": "deals"})
    return {"id": d.id, "from_stage": old, "stage": stage}
