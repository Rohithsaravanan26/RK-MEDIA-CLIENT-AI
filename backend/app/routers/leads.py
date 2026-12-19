from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.agents.qualification_agent import qualify_company, serialize_score
from app.agents.research_agent import run_company_research
from app.db import get_db
from app.models import Company, CompanyEvidenceFact, CompanyVideoProfile, Contact, LeadScore, OutreachLedger, User, Workspace
from app.schemas import MarkReachedRequest
from app.security import get_current_user, require_roles
from app.services.outreach_ledger import import_already_reached_csv, mark_company_reached
from app.services.realtime import publish_event

router = APIRouter(prefix="/leads", tags=["leads"])


def _serialize_company(c: Company) -> dict:
    return {
        "id": c.id,
        "display_name": c.display_name,
        "canonical_domain": c.canonical_domain,
        "website_url": c.website_url,
        "primary_industry": c.primary_industry,
        "country_code": c.country_code,
        "city": c.city,
        "timezone": c.timezone,
        "entity_type": c.entity_type,
        "rating": c.rating,
        "review_count": c.review_count,
        "phone_e164": c.phone_e164,
        "instagram_handle": c.instagram_handle,
        "linkedin_url": c.linkedin_url,
        "status": c.status,
        "outreach_status": c.outreach_status,
        "last_contacted_at": c.last_contacted_at.isoformat() if c.last_contacted_at else None,
        "last_contacted_channel": c.last_contacted_channel,
        "touch_count": c.touch_count,
        "cooldown_until": c.cooldown_until.isoformat() if c.cooldown_until else None,
        "latest_score": c.latest_score,
        "latest_tier": c.latest_tier,
        "source_attribution": c.source_attribution,
        "contacts": [
            {
                "id": ct.id,
                "full_name": ct.full_name,
                "role_title": ct.role_title,
                "email_normalized": ct.email_normalized,
                "email_verification_status": ct.email_verification_status,
                "email_source": ct.email_source,
                "is_suppressed": ct.is_suppressed,
            }
            for ct in c.contacts
        ],
    }


@router.get("")
def list_leads(
    country: str | None = Query(None),
    industry: str | None = Query(None),
    outreach_status: str | None = Query(None),
    min_score: int = Query(0),
    q: str | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(Company).where(Company.workspace_id == user.workspace_id)
    if country:
        stmt = stmt.where(Company.country_code == country.upper())
    if industry:
        stmt = stmt.where(Company.primary_industry == industry)
    if outreach_status:
        stmt = stmt.where(Company.outreach_status == outreach_status)
    if min_score > 0:
        stmt = stmt.where(Company.latest_score >= min_score)
    if q:
        stmt = stmt.where(Company.display_name.ilike(f"%{q}%"))
    rows = db.execute(stmt.order_by(desc(Company.latest_score), desc(Company.created_at)).limit(200)).scalars().all()
    return [_serialize_company(c) for c in rows]


@router.get("/export")
def export_leads_csv(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Company).where(Company.workspace_id == user.workspace_id).order_by(desc(Company.latest_score))).scalars().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["display_name", "domain", "industry", "country", "city", "score", "tier", "outreach_status", "last_channel", "touches", "instagram", "phone"])
    for c in rows:
        w.writerow([c.display_name, c.canonical_domain, c.primary_industry, c.country_code, c.city, c.latest_score, c.latest_tier, c.outreach_status, c.last_contacted_channel, c.touch_count, c.instagram_handle, c.phone_e164])
    return Response(content=buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=rk_media_leads.csv"})


@router.get("/{company_id}")
def get_lead(company_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Company, company_id)
    if not c or c.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Lead not found")
    facts = db.execute(select(CompanyEvidenceFact).where(CompanyEvidenceFact.company_id == c.id)).scalars().all()
    vp = db.get(CompanyVideoProfile, c.id)
    scores = db.execute(select(LeadScore).where(LeadScore.company_id == c.id).order_by(desc(LeadScore.scored_at)).limit(3)).scalars().all()
    ledger = db.execute(select(OutreachLedger).where(OutreachLedger.company_id == c.id).order_by(desc(OutreachLedger.contacted_at))).scalars().all()
    return {
        **_serialize_company(c),
        "notes": c.notes,
        "video_profile": {
            "youtube_channel_url": vp.youtube_channel_url,
            "youtube_subscribers": vp.youtube_subscribers,
            "total_videos": vp.total_videos,
            "long_form_last_90d": vp.long_form_last_90d,
            "shorts_last_90d": vp.shorts_last_90d,
            "avg_upload_gap_days": vp.avg_upload_gap_days,
            "has_active_editor_job": vp.has_active_editor_job,
            "peak_season_months": vp.peak_season_months,
            "video_opportunity_summary": vp.video_opportunity_summary,
            "recommended_package": vp.recommended_package,
        } if vp else None,
        "evidence_facts": [
            {
                "id": f.id,
                "fact_type": f.fact_type,
                "claim_text": f.claim_text,
                "source_url": f.source_url,
                "source_type": f.source_type,
                "verbatim_snippet": f.verbatim_snippet,
                "confidence": f.confidence,
            }
            for f in facts
        ],
        "scores": [serialize_score(s) for s in scores],
        "outreach_ledger": [
            {
                "id": l.id,
                "channel": l.channel,
                "direction": l.direction,
                "source": l.source,
                "outcome": l.outcome,
                "notes": l.notes,
                "contacted_at": l.contacted_at.isoformat() if l.contacted_at else None,
            }
            for l in ledger
        ],
    }


@router.post("/{company_id}/research")
def trigger_research(company_id: str, user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")), db: Session = Depends(get_db)):
    c = db.get(Company, company_id)
    if not c or c.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Lead not found")
    ws = db.get(Workspace, user.workspace_id)
    res = run_company_research(db, ws, c)
    score = qualify_company(db, c)
    db.commit()
    publish_event(user.workspace_id, "data.changed", {"scope": "leads", "company_id": c.id})
    return {"research": res, "score": serialize_score(score)}


@router.post("/{company_id}/mark-reached")
def mark_reached(
    company_id: str,
    body: MarkReachedRequest,
    user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
):
    c = db.get(Company, company_id)
    if not c or c.workspace_id != user.workspace_id:
        raise HTTPException(status_code=404, detail="Lead not found")
    entry = mark_company_reached(
        db,
        workspace_id=user.workspace_id,
        company=c,
        channel=body.channel,
        source="MANUAL_LOG",
        new_status=body.status,
        cooldown_days=body.cooldown_days,
        notes=body.notes,
        actor_id=user.id,
    )
    db.commit()
    publish_event(user.workspace_id, "data.changed", {"scope": "leads", "company_id": c.id, "status": c.outreach_status})
    return {"ledger_id": entry.id, "outreach_status": c.outreach_status, "cooldown_until": c.cooldown_until.isoformat() if c.cooldown_until else None}


@router.post("/import-already-reached")
async def import_already_reached(
    file: UploadFile = File(...),
    user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
):
    raw = (await file.read()).decode("utf-8", errors="replace")
    result = import_already_reached_csv(db, user.workspace_id, raw, actor_id=user.id)
    db.commit()
    return result
