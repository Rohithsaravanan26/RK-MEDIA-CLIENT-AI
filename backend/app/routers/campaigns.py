from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.db import get_db
from app.models import ApprovalRequest, Campaign, CampaignEnrollment, CampaignStep, Company, User, Workspace
from app.schemas import CampaignCreateRequest, CampaignEnrollRequest
from app.security import get_current_user, require_roles
from app.services.orchestrator import enroll_company_in_campaign

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


@router.get("")
def list_campaigns(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Campaign).where(Campaign.workspace_id == user.workspace_id).order_by(desc(Campaign.created_at))).scalars().all()
    out = []
    for c in rows:
        enrolled_count = int(db.execute(select(func.count(CampaignEnrollment.id)).where(CampaignEnrollment.campaign_id == c.id)).scalar_one())
        out.append({
            "id": c.id,
            "name": c.name,
            "status": c.status,
            "channel": c.channel,
            "target_countries": c.target_countries_json,
            "target_industries": c.target_industries_json,
            "min_lead_score": c.min_lead_score,
            "lia_assessment_id": c.lia_assessment_id,
            "max_new_leads_per_day": c.max_new_leads_per_day,
            "offer_angle": c.offer_angle,
            "enrolled_count": enrolled_count,
            "steps": [{"step_number": st.step_number, "delay_business_days": st.delay_business_days, "objective": st.objective, "subject_hint": st.subject_hint} for st in c.steps],
            "created_at": c.created_at.isoformat() if c.created_at else None,
        })
    return out


@router.post("")
def create_campaign(body: CampaignCreateRequest, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    c = Campaign(
        workspace_id=user.workspace_id,
        name=body.name,
        status="DRAFT",
        channel=body.channel,
        target_countries_json=body.target_countries,
        target_industries_json=body.target_industries,
        min_lead_score=body.min_lead_score,
        lia_assessment_id=body.lia_assessment_id,
        max_new_leads_per_day=body.max_new_leads_per_day,
        offer_angle=body.offer_angle,
    )
    db.add(c)
    db.flush()
    if body.steps:
        for st in body.steps:
            db.add(CampaignStep(campaign_id=c.id, step_number=st.step_number, delay_business_days=st.delay_business_days, objective=st.objective, subject_hint=st.subject_hint, template_guidance=st.template_guidance, require_owner_approval=st.require_owner_approval))
    else:
        db.add_all([
            CampaignStep(campaign_id=c.id, step_number=1, delay_business_days=0, objective="INTRO", subject_hint="48h vertical reels"),
            CampaignStep(campaign_id=c.id, step_number=2, delay_business_days=4, objective="CASE_STUDY_PROOF", subject_hint="Matching reel samples"),
            CampaignStep(campaign_id=c.id, step_number=3, delay_business_days=8, objective="SOFT_BREAKUP", subject_hint="Closing the loop"),
        ])
    record_audit(db, workspace_id=user.workspace_id, actor_type="USER", actor_id=user.id, action="CAMPAIGN_CREATED", resource_type="campaign", resource_id=c.id)
    db.commit()
    return {"id": c.id, "name": c.name, "status": c.status}


@router.post("/{campaign_id}/activate")
def activate_campaign(campaign_id: str, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    c = db.get(Campaign, campaign_id)
    if not c or c.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Campaign not found")
    c.status = "ACTIVE"
    c.approved_by_user_id = user.id
    c.approved_at = datetime.now(timezone.utc)
    record_audit(db, workspace_id=user.workspace_id, actor_type="USER", actor_id=user.id, action="CAMPAIGN_ACTIVATED", resource_type="campaign", resource_id=c.id)
    db.commit()
    return {"id": c.id, "status": c.status}


@router.post("/{campaign_id}/pause")
def pause_campaign(campaign_id: str, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    c = db.get(Campaign, campaign_id)
    if not c or c.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Campaign not found")
    c.status = "PAUSED"
    db.commit()
    return {"id": c.id, "status": c.status}


@router.post("/{campaign_id}/enroll")
def enroll_companies(campaign_id: str, body: CampaignEnrollRequest, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    c = db.get(Campaign, campaign_id)
    if not c or c.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Campaign not found")
    ws = db.get(Workspace, user.workspace_id)
    results = []
    for cid in body.company_ids:
        comp = db.get(Company, cid)
        if not comp or comp.workspace_id != ws.id:
            results.append({"company_id": cid, "enrolled": False, "reason": "Not found"})
            continue
        ok, reason, en = enroll_company_in_campaign(db, ws, c, comp)
        results.append({"company_id": cid, "company_name": comp.display_name, "enrolled": ok, "reason": reason, "state": en.state if en else None})
    db.commit()
    return {"campaign_id": c.id, "results": results}
