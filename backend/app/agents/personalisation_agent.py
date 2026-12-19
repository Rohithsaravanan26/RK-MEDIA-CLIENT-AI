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
    # Always display the clean, trustworthy RK Media Works portfolio URL in outreach messages (never ugly tracking URLs!)
    clean_portfolio_url = (workspace.portfolio_base_url or "https://rk-media-works.vercel.app/global").rstrip("/")
    tracked_url = clean_portfolio_url
    price_anchor = CURRENCY_HINTS.get(company.country_code.upper(), "$90 USD/edit")
    quote_url = build_whatsapp_quote_link(workspace.whatsapp_number, company.display_name, cat_label)
    first_name = (contact.first_name if contact and contact.first_name and contact.first_name.lower() != "team" else "")

    # Try free LLM first (only in SHADOW/LIVE when keys exist)
    model_used = "rk_official_outreach_voice"
    cited_ids = [f.id for f in facts[:2]] if facts else []
    subject = ""
    body = ""

    if workspace.execution_mode != "MOCK" and facts:
        facts_json = [{"fact_id": f.id, "claim": f.claim_text, "source": f.source_url} for f in facts[:4]]
        llm_res, model_used = call_free_llm_json(
            system_prompt=(
                "Write outreach strictly matching RK Media Works' exact warm, friendly, human collaboration voice:\n"
                "---\n"
                "Hey! Came across your work and really liked what you're creating.\n\n"
                "I'm reaching out from RK Media Works, a creative video editing and production studio.\n\n"
                "We work on cinematic event films, aftermovies, engaging reels and brand videos, helping production teams and businesses turn their footage into compelling visual stories.\n\n"
                "I'd love to explore the possibility of collaborating with your team as an editing partner, especially for ongoing or overflow projects.\n\n"
                "Here's our portfolio if you'd like to check out our work:\n"
                "https://rk-media-works.vercel.app/global\n\n"
                "Would you be open to exploring a collaboration?\n\n"
                "— RK Media Works\n"
                "---\n"
                "STRICT RULES:\n"
                "1. Keep this exact warm, natural, non-salesy tone and structure. Lightly personalize ONLY the opening line using VERIFIED_FACTS if a real detail exists — NEVER invent facts, awards, or relationships.\n"
                "2. Do NOT mention prices ($90, $75, packs, rates) on first outreach unless step >= 2.\n"
                "3. Do NOT mention '63-cut portfolio', 'Phemstar', or long technical specs on first outreach unless naturally relevant.\n"
                "4. Do NOT use markdown asterisks (**), brackets, or ugly redirect/tracking links. ALWAYS use the exact clean URL: https://rk-media-works.vercel.app/global\n"
                "5. Keep the subject short & human (e.g., 'Collaboration idea — editing partner' or 'Quick collab note for <Company>').\n"
                "6. For EMAIL only, end quietly with: Reply \"no thanks\" if you'd prefer not to hear from us.\n"
                "Return JSON: {\"subject\": \"...\", \"body_text\": \"...\", \"cited_fact_ids\": [\"...\"]}."
            ),
            user_prompt=(
                f"Channel: {channel} | Step: {step_number} | Recipient first name: {first_name or 'none'}\n"
                f"Company: {company.display_name} ({company.primary_industry}, {company.city or company.country_code})\n"
                f"Portfolio URL to include verbatim: {clean_portfolio_url}\n"
                f"VERIFIED_FACTS: {facts_json}"
            ),
            tier="fast",
            execution_mode=workspace.execution_mode,
        )
        if llm_res and llm_res.get("body_text"):
            subject = str(llm_res.get("subject", "")).strip()
            body = str(llm_res.get("body_text", "")).strip().replace("**", "")
            raw_cited = llm_res.get("cited_fact_ids") or []
            if isinstance(raw_cited, list):
                cited_ids = [str(x) for x in raw_cited]

    # Exact approved RK Media Works human voice (used in MOCK mode or LLM fallback)
    if not body:
        greeting = f"Hey {first_name}!" if first_name else "Hey!"
        if channel in ("INSTAGRAM_ASSISTED", "WHATSAPP_ASSISTED", "LINKEDIN_ASSISTED"):
            subject = f"Collaboration with {company.display_name}"
            body = (
                f"{greeting} Came across {company.display_name}'s work and really liked what you're creating.\n\n"
                f"I'm reaching out from RK Media Works, a creative video editing and production studio.\n\n"
                f"We work on cinematic event films, aftermovies, engaging reels and brand videos, helping production teams and businesses turn their footage into compelling visual stories.\n\n"
                f"I'd love to explore collaborating with your team as an editing partner, especially for ongoing or overflow projects.\n\n"
                f"Here's our portfolio:\n{clean_portfolio_url}\n\n"
                f"Would you be open to exploring a collaboration?\n\n"
                f"— RK Media Works"
            )
        elif step_number >= 2:
            subject = f"Re: collaboration with {company.display_name}"
            body = (
                f"{greeting} Just circling back in case my earlier note got buried.\n\n"
                f"If your team ever needs a reliable editing partner for event films, aftermovies, or ongoing reels during busy weeks, I'd love to help.\n\n"
                f"Our portfolio is here anytime you'd like to take a look:\n{clean_portfolio_url}\n\n"
                f"Would you be open to a quick chat?\n\n"
                f"— RK Media Works\n"
                f"Reply \"no thanks\" if you'd prefer not to hear from us."
            )
        else:
            subject = f"Editing partner for {company.display_name}?"
            body = (
                f"{greeting} Came across your work and really liked what you're creating.\n\n"
                f"I'm reaching out from RK Media Works, a creative video editing and production studio.\n\n"
                f"We work on cinematic event films, aftermovies, engaging reels and brand videos, helping production teams and businesses turn their footage into compelling visual stories.\n\n"
                f"I'd love to explore the possibility of collaborating with your team as an editing partner, especially for ongoing or overflow projects.\n\n"
                f"Here's our portfolio if you'd like to check out our work:\n"
                f"{clean_portfolio_url}\n\n"
                f"Would you be open to exploring a collaboration?\n\n"
                f"— RK Media Works\n\n"
                f"Reply \"no thanks\" if you'd prefer not to hear from us."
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
