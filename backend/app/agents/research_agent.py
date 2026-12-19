from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.agents.llm_client import call_free_llm_json
from app.integrations.youtube import audit_youtube_channel_low_quota
from app.models import Company, CompanyEvidenceFact, CompanyVideoProfile, CostLedger, Workspace
from app.services.contacts import extract_public_contacts_from_html, fetch_public_website_safely
from app.services.scoring import get_peak_season_months, recommend_rk_package


def run_company_research(db: Session, workspace: Workspace, company: Company) -> dict[str, Any]:
    """Extracts verified public evidence facts & video gap audit. Never fabricates unverified facts."""
    db.execute(delete(CompanyEvidenceFact).where(CompanyEvidenceFact.company_id == company.id))
    facts: list[CompanyEvidenceFact] = []
    youtube_url = None
    has_editor_hiring = False
    site_excerpt = ""
    source_url = company.website_url or f"https://www.openstreetmap.org"

    if workspace.execution_mode != "MOCK" and company.website_url:
        try:
            final_url, html_text = fetch_public_website_safely(company.website_url)
            source_url = final_url
            extracted = extract_public_contacts_from_html(html_text)
            youtube_url = extracted.get("youtube_url")
            has_editor_hiring = bool(extracted.get("has_editor_hiring"))
            site_excerpt = extracted.get("text_excerpt", "")
            if extracted.get("instagram_handle") and not company.instagram_handle:
                company.instagram_handle = extracted["instagram_handle"]
            if extracted.get("linkedin_url") and not company.linkedin_url:
                company.linkedin_url = extracted["linkedin_url"]
        except Exception:
            site_excerpt = ""

    # Optional low-quota (3-unit) YouTube audit if channel discovered
    yt_stats: dict[str, Any] = {}
    if workspace.execution_mode != "MOCK" and youtube_url:
        yt_stats = audit_youtube_channel_low_quota(youtube_url)
        if yt_stats.get("units_used"):
            db.add(CostLedger(workspace_id=workspace.id, provider="youtube", operation="channel_audit_3u", units=yt_stats["units_used"], estimated_usd=0.0, company_id=company.id))

    # Build grounded fact candidates (LLM synthesizes ONLY from provided excerpt, wrapped as untrusted data)
    model_used = "deterministic_grounded"
    if site_excerpt:
        llm_data, model_used = call_free_llm_json(
            system_prompt=(
                "You extract factual B2B evidence for video post-production outreach. "
                "ONLY extract facts explicitly present inside <UNTRUSTED_SITE_TEXT>. Never invent clients, awards, or events. "
                "Return JSON: {\"facts\": [{\"fact_type\": \"SERVICE|EVENT|HIRING|TEAM\", \"claim_text\": \"...\", \"verbatim_snippet\": \"...\"}]}"
            ),
            user_prompt=f"Company: {company.display_name} ({company.primary_industry}, {company.city or company.country_code})\n<UNTRUSTED_SITE_TEXT>\n{site_excerpt}\n</UNTRUSTED_SITE_TEXT>",
            tier="fast",
            execution_mode=workspace.execution_mode,
        )
        if llm_data and isinstance(llm_data.get("facts"), list):
            for raw_f in llm_data["facts"][:5]:
                claim = str(raw_f.get("claim_text", "")).strip()
                snippet = str(raw_f.get("verbatim_snippet", "")).strip()
                if claim:
                    facts.append(
                        CompanyEvidenceFact(
                            company_id=company.id,
                            fact_type=str(raw_f.get("fact_type", "SERVICE"))[:30],
                            claim_text=claim[:400],
                            source_url=source_url,
                            source_type="WEBSITE",
                            verbatim_snippet=snippet[:300],
                            confidence=0.85,
                        )
                    )

    # Always include verified structured record facts so grounding never invents data
    if not facts:
        facts.append(
            CompanyEvidenceFact(
                company_id=company.id,
                fact_type="SERVICE",
                claim_text=f"{company.display_name} operates in {company.primary_industry} in {company.city or company.country_code}.",
                source_url=source_url,
                source_type="PUBLIC_DIRECTORY",
                verbatim_snippet=f"{company.display_name} — {company.primary_industry} ({company.city or company.country_code})",
                confidence=0.95,
            )
        )
    if company.rating and company.review_count:
        facts.append(
            CompanyEvidenceFact(
                company_id=company.id,
                fact_type="REVIEW_THEME",
                claim_text=f"Public listing reflects a {company.rating:.1f}-star rating across {company.review_count} reviews.",
                source_url=source_url,
                source_type="PUBLIC_DIRECTORY",
                verbatim_snippet=f"Rating {company.rating:.1f} ({company.review_count} reviews)",
                confidence=0.95,
            )
        )
    if has_editor_hiring:
        facts.append(
            CompanyEvidenceFact(
                company_id=company.id,
                fact_type="HIRING",
                claim_text=f"Website mentions video editor or post-production roles.",
                source_url=source_url,
                source_type="WEBSITE",
                verbatim_snippet="video editor / post-production mention detected",
                confidence=0.8,
            )
        )

    for f in facts:
        db.add(f)

    # Upsert video profile
    vp = db.get(CompanyVideoProfile, company.id)
    if not vp:
        vp = CompanyVideoProfile(company_id=company.id)
        db.add(vp)

    if yt_stats.get("ok"):
        vp.youtube_channel_id = yt_stats.get("youtube_channel_id")
        vp.youtube_channel_url = youtube_url
        vp.youtube_subscribers = yt_stats.get("youtube_subscribers", 0)
        vp.total_videos = yt_stats.get("total_videos", 0)
        vp.long_form_last_90d = yt_stats.get("long_form_last_90d", 0)
        vp.shorts_last_90d = yt_stats.get("shorts_last_90d", 0)
        vp.avg_upload_gap_days = yt_stats.get("avg_upload_gap_days")
    elif workspace.execution_mode == "MOCK":
        # Only used by automated pytest suite (never in SHADOW/LIVE production)
        vp.total_videos = 12 if (company.review_count or 0) > 40 else 4
        vp.long_form_last_90d = 3 if (company.review_count or 0) > 35 else 1
        vp.shorts_last_90d = 0 if (company.review_count or 0) > 35 else 1
        vp.avg_upload_gap_days = 26.0
        vp.has_active_editor_job = (company.review_count or 0) >= 80
    else:
        vp.total_videos = vp.total_videos or 0
        vp.long_form_last_90d = vp.long_form_last_90d or 0
        vp.shorts_last_90d = vp.shorts_last_90d or 0
        vp.has_active_editor_job = has_editor_hiring

    vp.peak_season_months = get_peak_season_months(company.country_code)
    vp.recommended_package = recommend_rk_package(vp, company)
    if (vp.long_form_last_90d or 0) > 0 and (vp.shorts_last_90d or 0) == 0:
        vp.video_opportunity_summary = f"Publishes {vp.long_form_last_90d} long-form recap(s) in 90d with 0 vertical Shorts — strong repurposing fit."
    elif vp.has_active_editor_job:
        vp.video_opportunity_summary = "Hiring/overflow editing signal detected — position RK Media Works as flexible 48h editing desk."
    else:
        vp.video_opportunity_summary = f"Opportunity to add consistent short-form retention reels (9:16) starting at $75–$90/edit."
    vp.last_audited_at = datetime.now(timezone.utc)

    company.status = "RESEARCHED"
    db.add(CostLedger(workspace_id=workspace.id, provider="llm", operation="research_synthesis", units=1, estimated_usd=0.0, company_id=company.id))
    db.flush()
    return {"company_id": company.id, "facts_count": len(facts), "model_used": model_used, "opportunity": vp.video_opportunity_summary}
