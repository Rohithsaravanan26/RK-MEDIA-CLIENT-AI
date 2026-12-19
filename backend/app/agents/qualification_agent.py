from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company, CompanyEvidenceFact, CompanyVideoProfile, Contact, LeadScore
from app.services.scoring import compute_lead_score


def qualify_company(db: Session, company: Company) -> LeadScore:
    contacts = db.execute(select(Contact).where(Contact.company_id == company.id)).scalars().all()
    facts = db.execute(select(CompanyEvidenceFact).where(CompanyEvidenceFact.company_id == company.id)).scalars().all()
    vp = db.get(CompanyVideoProfile, company.id)

    res = compute_lead_score(company, contacts, vp, facts)
    primary_contact = contacts[0] if contacts else None

    score = LeadScore(
        company_id=company.id,
        contact_id=primary_contact.id if primary_contact else None,
        rubric_version="v1.0",
        total_score=res["total_score"],
        fit_score=res["fit_score"],
        activity_score=res["activity_score"],
        video_opportunity_score=res["video_opportunity_score"],
        contactability_score=res["contactability_score"],
        tier=res["tier"],
        reasoning_json={**res["reasoning"], "recommended_package": res["recommended_package"]},
    )
    db.add(score)

    company.latest_score = res["total_score"]
    company.latest_tier = res["tier"]
    if res["tier"] in ("A_HOT", "B_WARM") and company.outreach_status not in ("EXISTING_CLIENT", "DO_NOT_CONTACT"):
        company.status = "QUALIFIED"
    elif res["tier"] == "DISQUALIFIED":
        company.status = "DISQUALIFIED"

    db.flush()
    return score


def serialize_score(score: LeadScore) -> dict[str, Any]:
    return {
        "id": score.id,
        "total_score": score.total_score,
        "fit_score": score.fit_score,
        "activity_score": score.activity_score,
        "video_opportunity_score": score.video_opportunity_score,
        "contactability_score": score.contactability_score,
        "tier": score.tier,
        "reasoning": score.reasoning_json,
        "scored_at": score.scored_at.isoformat() if score.scored_at else None,
    }
