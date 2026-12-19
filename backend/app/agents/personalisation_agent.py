from __future__ import annotations

import uuid
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.llm_client import call_free_llm_json
from app.config import get_settings
from app.models import (
    Company,
    CompanyEvidenceFact,
    CompanyVideoProfile,
    Contact,
    MessageDraft,
    PortfolioAsset,
    Workspace,
)
from app.services.embeddings import match_best_portfolio_asset
from app.services.validator import validate_draft

CURRENCY_HINTS = {
    "US": "$90 USD/edit",
    "CA": "$90 USD/edit (~CAD $125)",
    "UK": "$90 USD/edit (~£70)",
    "AU": "$90 USD/edit (~AUD $135)",
    "AE": "$90 USD/edit (~AED 330)",
    "DE": "$90 USD/edit (~€83)",
    "FR": "$90 USD/edit (~€83)",
    "NL": "$90 USD/edit (~€83)",
}

CATEGORY_LABELS = {
    "event-edits": "Events & Aftermovies (18 cuts)",
    "event-decorations-edits": "Event Décor & Stage Reveals (8 cuts)",
    "wedding-decoration-edit": "Wedding Décor & Floral Reveals (8 cuts)",
    "wedding-edits": "Wedding Films (2 cuts)",
    "pre-wedding-edits": "Pre-Wedding Stories (4 cuts)",
    "content-creator-edits": "Event Promo & Creator Reels (6 cuts)",
    "documentary-style": "Documentary & Brand Stories (4 cuts)",
    "motion-graphics-and-ai-edits": "Motion Graphics & AI Edits (3 cuts)",
    "catering-edits": "Culinary & Catering Reels (3 cuts)",
    "real-estate-edits": "Real Estate & Architecture (7 cuts)",
}


def build_whatsapp_quote_link(wa_number: str, company_name: str, category_label: str) -> str:
    txt = f"Hi RK Media Works! I'm reaching out from {company_name} regarding {category_label} editing ($90 Fast & Retention / $375 5-Pack)."
    return f"https://wa.me/{wa_number}?text={quote(txt)}"


def generate_personalised_draft(
    db: Session,
    workspace: Workspace,
    company: Company,
    contact: Contact | None = None,
    *,
    channel: str = "EMAIL",
    step_number: int = 1,
    offer_angle: str = "FAST_RETENTION_90",
    enrollment_id: str | None = None,
    tracking_token: str | None = None,
) -> MessageDraft:
    s = get_settings()
    facts = db.execute(select(CompanyEvidenceFact).where(CompanyEvidenceFact.company_id == company.id)).scalars().all()
    vp = db.get(CompanyVideoProfile, company.id)
    valid_ids = {f.id for f in facts}
    primary_fact = facts[0] if facts else None

    asset: PortfolioAsset | None = match_best_portfolio_asset(
        db,
        workspace.id,
        company.primary_industry,
        f"{company.city or ''} {vp.video_opportunity_summary if vp else ''}",
    )
    cat_slug = asset.category_slug if asset else "event-edits"
    cat_label = CATEGORY_LABELS.get(cat_slug, "Event Editing")
    direct_portfolio_url = asset.preview_url if asset else f"{workspace.portfolio_base_url.rstrip('/')}/work?category={cat_slug}"

    token = tracking_token or uuid.uuid4().hex[:18]
    tracked_url = f"{s.public_base_url.rstrip('/')}/r/{token}?target={quote(direct_portfolio_url, safe='')}&cid={company.id}"
    price_anchor = CURRENCY_HINTS.get(company.country_code.upper(), "$90 USD/edit")
    quote_url = build_whatsapp_quote_link(workspace.whatsapp_number, company.display_name, cat_label)
    first_name = (contact.first_name if contact and contact.first_name else "there")

    # Try free LLM first (only in SHADOW/LIVE when keys exist)
    model_used = "deterministic_rk_copywriter"
    cited_ids = [f.id for f in facts[:2]] if facts else []
    subject = ""
    body = ""

    if workspace.execution_mode != "MOCK" and facts:
        facts_json = [{"fact_id": f.id, "claim": f.claim_text, "source": f.source_url} for f in facts[:4]]
        llm_res, model_used = call_free_llm_json(
            system_prompt=(
                "You write ultra-concise, grounded B2B outreach for RK Media Works (post-production studio, 63 portfolio cuts, "
                "prior US client Phemstar Event Productions in DMV, pricing: $75 Basic, $90 Fast & Retention 48h, $375 5-Pack, $690 10-Pack, $1,199/mo partner). "
                "NEVER invent facts, awards, or relationships not in VERIFIED_FACTS. "
                "Avoid banned clichés ('I hope this email finds you well', 'synergy', 'game-changer'). "
                "Return JSON: {\"subject\": \"...\", \"body_text\": \"...\", \"cited_fact_ids\": [\"...\"]}. "
                "Keep email under 140 words and include a plain-text opt-out line ('Reply \"no thanks\" to opt out.')."
            ),
            user_prompt=(
                f"Channel: {channel} | Step: {step_number} | Recipient first name: {first_name}\n"
                f"Company: {company.display_name} ({company.primary_industry}, {company.city or company.country_code})\n"
                f"Opportunity: {vp.video_opportunity_summary if vp else 'Short-form vertical reel repurposing'}\n"
                f"Portfolio link to include verbatim: {tracked_url} ({cat_label})\n"
                f"Pricing anchor: {price_anchor}\n"
                f"VERIFIED_FACTS: {facts_json}"
            ),
            tier="pro",
            execution_mode=workspace.execution_mode,
        )
        if llm_res and llm_res.get("body_text"):
            subject = str(llm_res.get("subject", "")).strip()
            body = str(llm_res.get("body_text", "")).strip()
            raw_cited = llm_res.get("cited_fact_ids") or []
            if isinstance(raw_cited, list):
                cited_ids = [str(x) for x in raw_cited]

    # Grounded high-converting deterministic template (used in MOCK mode or LLM fallback)
    if not body:
        fact_line = (
            primary_fact.claim_text.rstrip(".")
            if primary_fact
            else f"your {company.primary_industry.lower()} work in {company.city or company.country_code}"
        )
        gap_line = (
            vp.video_opportunity_summary
            if vp and vp.video_opportunity_summary
            else "Turning each event recap into punchy 9:16 retention reels keeps your booking calendar full."
        )
        if channel in ("INSTAGRAM_ASSISTED", "WHATSAPP_ASSISTED", "LINKEDIN_ASSISTED"):
            subject = f"{company.display_name} — quick reel editing note"
            body = (
                f"Hey {first_name} — saw {company.display_name}'s {company.primary_industry.lower()} work "
                f"({company.city or company.country_code}). I run post-production at RK Media Works — we edit for US event teams "
                f"like Phemstar Event Productions (DMV) and keep 63 real cuts live here: {direct_portfolio_url}\n\n"
                f"Fast & Retention reels run {price_anchor} (48h turnaround, 2 revisions) or $375 for a 5-Pack. "
                f"Open to seeing how we'd cut your next event recap?"
            )
        elif step_number >= 2:
            subject = f"Re: short-form reels for {company.display_name}"
            body = (
                f"Hi {first_name},\n\n"
                f"Quick follow-up with the closest match from our archive — {cat_label}: {tracked_url}\n\n"
                f"We handle overflow event post-production (3s hooks, kinetic captions, layered SFX, color grade) "
                f"at {price_anchor}, or $375 for a Viral 5-Pack / $690 for a 10-Pack — with 48-hour delivery.\n\n"
                f"Worth testing one reel on your next event drop? (Just reply 'no thanks' to opt out.)\n\n"
                f"— RK Media Works\n{workspace.physical_postal_address}"
            )
        else:
            subject = f"48h vertical reels for {company.display_name}?"
            offer_line = (
                f"Our team can cut a watermarked 15s hook sample from your public footage so you can judge pacing risk-free."
                if offer_angle == "FREE_HOOK_AUDIT"
                else f"Standard Fast & Retention edits are {price_anchor} (48h turnaround, 2 revisions), with a $375 5-Pack and $1,199/mo partner desk."
            )
            body = (
                f"Hi {first_name},\n\n"
                f"I noticed {fact_line}. {gap_line}\n\n"
                f"I'm reaching out from RK Media Works — we edit event reels and aftermovies internationally "
                f"(including Phemstar Event Productions in DMV, USA). Closest samples to your craft — {cat_label}: {tracked_url}\n\n"
                f"{offer_line}\n\n"
                f"Would a quick test edit or sample reel comparison be useful before your next busy stretch?\n\n"
                f"— RK Media Works | {workspace.portfolio_base_url}\n"
                f"If you'd prefer not to hear from us, simply reply 'unsubscribe' or use the opt-out link."
            )
        if primary_fact:
            cited_ids = [primary_fact.id]

    vr = validate_draft(
        subject=subject,
        body_text=body,
        cited_fact_ids=cited_ids,
        valid_fact_ids=valid_ids,
        channel=channel,
        require_opt_out=(channel == "EMAIL"),
    )

    draft = MessageDraft(
        workspace_id=workspace.id,
        company_id=company.id,
        contact_id=contact.id if contact else None,
        enrollment_id=enrollment_id,
        step_number=step_number,
        channel=channel,
        subject=subject,
        body_text=body,
        cited_fact_ids_json=cited_ids,
        matched_portfolio_asset_id=asset.id if asset else None,
        tracked_portfolio_url=tracked_url,
        quote_link_url=quote_url,
        validation_status=vr.status,
        validation_issues_json=vr.issues,
        model_used=model_used,
    )
    db.add(draft)
    db.flush()
    return draft
