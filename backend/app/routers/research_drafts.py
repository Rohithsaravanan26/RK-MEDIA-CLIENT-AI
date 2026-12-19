from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.personalisation_agent import generate_personalised_draft
from app.db import get_db
from app.models import (
    ApprovalRequest,
    AssistedActionQueue,
    Company,
    CompanyEvidenceFact,
    Contact,
    MessageDraft,
    PortfolioAsset,
    User,
    Workspace,
)
from app.schemas import DraftGenerateRequest, DraftUpdateRequest
from app.security import get_current_user, require_roles
from app.services.orchestrator import dispatch_single_draft
from app.services.outreach_ledger import mark_company_reached
from app.services.realtime import publish_event
from app.services.validator import validate_draft

router = APIRouter(tags=["research-drafts"])


@router.get("/research")
def list_research_dossiers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    companies = db.execute(
        select(Company).where(Company.workspace_id == user.workspace_id).order_by(desc(Company.latest_score)).limit(100)
    ).scalars().all()
    out = []
    for c in companies:
        facts = db.execute(select(CompanyEvidenceFact).where(CompanyEvidenceFact.company_id == c.id)).scalars().all()
        vp = c.video_profile
        out.append({
            "company_id": c.id,
            "display_name": c.display_name,
            "primary_industry": c.primary_industry,
            "country_code": c.country_code,
            "city": c.city,
            "latest_score": c.latest_score,
            "latest_tier": c.latest_tier,
            "outreach_status": c.outreach_status,
            "facts": [
                {"id": f.id, "fact_type": f.fact_type, "claim_text": f.claim_text, "source_url": f.source_url, "verbatim_snippet": f.verbatim_snippet}
                for f in facts
            ],
            "video_profile": {
                "total_videos": vp.total_videos,
                "long_form_last_90d": vp.long_form_last_90d,
                "shorts_last_90d": vp.shorts_last_90d,
                "avg_upload_gap_days": vp.avg_upload_gap_days,
                "has_active_editor_job": vp.has_active_editor_job,
                "video_opportunity_summary": vp.video_opportunity_summary,
                "recommended_package": vp.recommended_package,
            } if vp else None,
        })
    return out


@router.get("/drafts")
def list_drafts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(MessageDraft).where(MessageDraft.workspace_id == user.workspace_id).order_by(desc(MessageDraft.created_at)).limit(100)
    ).scalars().all()
    out = []
    for d in rows:
        comp = db.get(Company, d.company_id)
        asset = db.get(PortfolioAsset, d.matched_portfolio_asset_id) if d.matched_portfolio_asset_id else None
        out.append({
            "id": d.id,
            "company_id": d.company_id,
            "company_name": comp.display_name if comp else "",
            "company_country": comp.country_code if comp else "",
            "company_outreach_status": comp.outreach_status if comp else "",
            "channel": d.channel,
            "step_number": d.step_number,
            "subject": d.subject,
            "body_text": d.body_text,
            "cited_fact_ids": d.cited_fact_ids_json,
            "matched_portfolio": {"title": asset.title, "category_slug": asset.category_slug, "preview_url": asset.preview_url} if asset else None,
            "tracked_portfolio_url": d.tracked_portfolio_url,
            "quote_link_url": d.quote_link_url,
            "validation_status": d.validation_status,
            "validation_issues": d.validation_issues_json,
            "model_used": d.model_used,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        })
    return out


@router.post("/drafts/generate")
def generate_draft(body: DraftGenerateRequest, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    comp = db.get(Company, body.company_id)
    if not comp or comp.workspace_id != ws.id:
        raise HTTPException(status_code=404, detail="Company not found")
    contact = db.get(Contact, body.contact_id) if body.contact_id else db.execute(select(Contact).where(Contact.company_id == comp.id)).scalars().first()
    d = generate_personalised_draft(db, ws, comp, contact, channel=body.channel, step_number=body.step_number, offer_angle=body.offer_angle)
    db.commit()
    return {"id": d.id, "subject": d.subject, "body_text": d.body_text, "validation_status": d.validation_status, "validation_issues": d.validation_issues_json}


@router.patch("/drafts/{draft_id}")
def update_draft(draft_id: str, body: DraftUpdateRequest, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    d = db.get(MessageDraft, draft_id)
    if not d or d.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    if body.subject is not None:
        d.subject = body.subject
    if body.body_text is not None:
        d.body_text = body.body_text
    facts = db.execute(select(CompanyEvidenceFact.id).where(CompanyEvidenceFact.company_id == d.company_id)).scalars().all()
    vr = validate_draft(subject=d.subject, body_text=d.body_text, cited_fact_ids=d.cited_fact_ids_json or [], valid_fact_ids=set(facts), channel=d.channel, require_opt_out=(d.channel == "EMAIL"))
    d.validation_status = vr.status
    d.validation_issues_json = vr.issues
    db.commit()
    return {"id": d.id, "validation_status": d.validation_status, "validation_issues": d.validation_issues_json}


@router.post("/drafts/{draft_id}/approve")
def approve_and_dispatch(draft_id: str, send_now: bool = False, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    d = db.get(MessageDraft, draft_id)
    if not d or d.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    ws = db.get(Workspace, user.workspace_id)
    d.validation_status = "APPROVED"
    d.approved_by_user_id = user.id
    d.approved_at = datetime.now(timezone.utc)
    # Resolve matching approval requests
    reqs = db.execute(select(ApprovalRequest).where(ApprovalRequest.resource_id == d.id, ApprovalRequest.status == "PENDING")).scalars().all()
    for r in reqs:
        r.status = "APPROVED"
        r.decided_by_user_id = user.id
        r.decided_at = datetime.now(timezone.utc)

    dispatch_msg = "Approved (ready for dispatch)"
    if send_now and d.channel == "EMAIL":
        ok, dispatch_msg = dispatch_single_draft(db, ws, d, force_ignore_window=True)
        if not ok:
            db.commit()
            raise HTTPException(status_code=400, detail=dispatch_msg)
    db.commit()
    publish_event(user.workspace_id, "data.changed", {"scope": "messages", "draft_id": d.id})
    return {"id": d.id, "validation_status": d.validation_status, "message": dispatch_msg}


@router.post("/drafts/{draft_id}/reject")
def reject_draft(draft_id: str, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    d = db.get(MessageDraft, draft_id)
    if not d or d.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    d.validation_status = "REJECTED"
    db.commit()
    return {"id": d.id, "validation_status": d.validation_status}


@router.post("/drafts/{draft_id}/regenerate")
def regenerate_draft(draft_id: str, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    """Rewrites an existing draft cleanly in RK Media Works' approved warm collaboration voice."""
    old = db.get(MessageDraft, draft_id)
    if not old or old.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Draft not found")
    ws = db.get(Workspace, user.workspace_id)
    comp = db.get(Company, old.company_id)
    contact = db.get(Contact, old.contact_id) if old.contact_id else None
    fresh = generate_personalised_draft(db, ws, comp, contact, channel=old.channel, step_number=old.step_number, enrollment_id=old.enrollment_id)
    old.subject = fresh.subject
    old.body_text = fresh.body_text
    old.tracked_portfolio_url = fresh.tracked_portfolio_url
    old.validation_status = fresh.validation_status
    old.validation_issues_json = fresh.validation_issues_json
    old.model_used = fresh.model_used
    db.delete(fresh)
    db.commit()
    publish_event(user.workspace_id, "data.changed", {"scope": "messages", "draft_id": old.id})
    return {"id": old.id, "subject": old.subject, "body_text": old.body_text, "validation_status": old.validation_status}


@router.get("/assisted-queue")
def list_assisted_queue(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(AssistedActionQueue)
        .where(AssistedActionQueue.workspace_id == user.workspace_id)
        .order_by(AssistedActionQueue.status.asc(), desc(AssistedActionQueue.priority_score))
        .limit(100)
    ).scalars().all()
    out = []
    for item in rows:
        comp = db.get(Company, item.company_id)
        out.append({
            "id": item.id,
            "company_id": item.company_id,
            "company_name": comp.display_name if comp else "",
            "company_outreach_status": comp.outreach_status if comp else "",
            "channel": item.channel,
            "draft_text": item.draft_text,
            "action_url": item.action_url,
            "priority_score": item.priority_score,
            "status": item.status,
            "completed_at": item.completed_at.isoformat() if item.completed_at else None,
        })
    return out


@router.post("/assisted-queue/{item_id}/complete")
def complete_assisted_action(
    item_id: str,
    outcome: str = "SENT_CONFIRMED",
    user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
):
    item = db.get(AssistedActionQueue, item_id)
    if not item or item.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Queue item not found")
    item.status = "SKIPPED" if outcome == "SKIPPED" else "SENT_CONFIRMED"
    item.completed_by_user_id = user.id
    item.completed_at = datetime.now(timezone.utc)
    if item.status == "SENT_CONFIRMED":
        comp = db.get(Company, item.company_id)
        if comp:
            mark_company_reached(
                db,
                workspace_id=user.workspace_id,
                company=comp,
                channel=item.channel,
                source="ASSISTED_QUEUE",
                contact_id=item.contact_id,
                outcome="SENT",
                notes="Owner confirmed manual send via 1-click Assisted Queue",
                actor_id=user.id,
            )
    db.commit()
    publish_event(user.workspace_id, "data.changed", {"scope": "quick_send", "item_id": item.id, "status": item.status})
    return {"id": item.id, "status": item.status}
