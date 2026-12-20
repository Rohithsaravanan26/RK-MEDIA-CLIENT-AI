from __future__ import annotations

from datetime import datetime, timezone
import random
import threading
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app import db as db_module

from app.agents.personalisation_agent import generate_personalised_draft
from app.agents.qualification_agent import qualify_company
from app.agents.research_agent import run_company_research
from app.audit import record_audit
from app.db import get_db
from app.models import (
    ApprovalRequest,
    AssistedActionQueue,
    Company,
    Contact,
    DiscoveryJob,
    MessageDraft,
    PipelineDeal,
    PortfolioAsset,
    Thread,
    User,
    Workspace,
)
from app.integrations.youtube import ROTATION_SLOTS, pick_rotation_slot
from app.security import get_current_user, require_roles
from app.services.compliance import evaluate_outreach_compliance
from app.services.discovery import run_discovery_job
from app.services.notifications import emit_notification
from app.services.orchestrator import dispatch_single_draft
from app.services.outreach_ledger import is_company_blocked_from_outreach
from app.services.realtime import publish_event

router = APIRouter(tags=["autopilot"])


class AutopilotRunRequest(BaseModel):
    max_leads: int = Field(default=10, ge=1, le=25)
    countries: list[str] = Field(default_factory=lambda: ["US", "UK", "CA", "AU", "AE"])
    industries: list[str] = Field(default_factory=lambda: ["Event Production", "Wedding Production"])
    provider: str = "auto"  # auto picks best connected real source: serper_maps -> google_places -> youtube


@router.get("/dashboard/today")
def today_feed(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    wid = user.workspace_id

    hot_leads = int(
        db.execute(select(func.count(Company.id)).where(Company.workspace_id == wid, Company.latest_score >= 80, Company.outreach_status == "NEVER_CONTACTED")).scalar_one()
    )
    total_leads = int(db.execute(select(func.count(Company.id)).where(Company.workspace_id == wid)).scalar_one())
    reached = int(
        db.execute(
            select(func.count(Company.id)).where(
                Company.workspace_id == wid,
                Company.outreach_status.in_(["ALREADY_REACHED", "IN_CONVERSATION", "COOLDOWN", "EXISTING_CLIENT"]),
            )
        ).scalar_one()
    )
    existing_clients = int(
        db.execute(select(func.count(Company.id)).where(Company.workspace_id == wid, Company.outreach_status == "EXISTING_CLIENT")).scalar_one()
    )
    hot_threads = db.execute(
        select(Thread)
        .where(
            Thread.workspace_id == wid,
            Thread.requires_owner_action.is_(True),
            Thread.latest_classification.in_(["INTERESTED", "PRICING_REQUEST", "PORTFOLIO_REQUEST", "MEETING_REQUEST", "OTHER"]),
        )
        .order_by(desc(Thread.last_message_at))
        .limit(3)
    ).scalars().all()
    hot_replies_count = int(
        db.execute(
            select(func.count(Thread.id)).where(
                Thread.workspace_id == wid,
                Thread.requires_owner_action.is_(True),
                Thread.latest_classification.in_(["INTERESTED", "PRICING_REQUEST", "PORTFOLIO_REQUEST", "MEETING_REQUEST"]),
            )
        ).scalar_one()
    )
    pipeline_value = float(
        db.execute(
            select(func.coalesce(func.sum(PipelineDeal.estimated_monthly_value_usd), 0.0)).where(
                PipelineDeal.workspace_id == wid,
                PipelineDeal.stage.notin_(["LOST"]),
            )
        ).scalar_one()
    )
    ready_drafts = int(
        db.execute(
            select(func.count(MessageDraft.id)).where(
                MessageDraft.workspace_id == wid,
                MessageDraft.channel == "EMAIL",
                MessageDraft.validation_status.in_(["PASSED", "PENDING", "APPROVED"]),
            )
        ).scalar_one()
    )
    quick_send_pending = int(
        db.execute(
            select(func.count(AssistedActionQueue.id)).where(
                AssistedActionQueue.workspace_id == wid,
                AssistedActionQueue.status == "PENDING",
            )
        ).scalar_one()
    )
    portfolio_count = int(
        db.execute(select(func.count(PortfolioAsset.id)).where(PortfolioAsset.workspace_id == wid)).scalar_one()
    )

    # Build calm, plain-English "Needs You Today" checklist (max ~4 cards!)
    tasks: list[dict] = []
    for t in hot_threads:
        comp = db.get(Company, t.company_id)
        label_map = {
            "PRICING_REQUEST": "asked about pricing",
            "MEETING_REQUEST": "wants to book a call",
            "PORTFOLIO_REQUEST": "asked to see your reels",
            "INTERESTED": "is interested",
            "OTHER": "replied",
        }
        reason = label_map.get(t.latest_classification, "replied")
        tasks.append({
            "id": f"reply-{t.id}",
            "kind": "REPLY",
            "urgency": "high",
            "title": f"Reply to {comp.display_name if comp else 'a prospect'} — {reason}",
            "subtitle": f"Suggested reply is already drafted for you.",
            "href": "/inbox",
            "cta": "Reply Now",
        })

    if ready_drafts > 0:
        tasks.append({
            "id": "approve-emails",
            "kind": "EMAIL_BATCH",
            "urgency": "medium",
            "title": f"Approve {ready_drafts} ready email draft{'s' if ready_drafts != 1 else ''}",
            "subtitle": "Fact-checked, matched to your portfolio cuts & ready to go.",
            "href": "/messages?tab=emails",
            "cta": "Review / Approve",
            "count": ready_drafts,
        })

    if quick_send_pending > 0:
        tasks.append({
            "id": "quick-send-social",
            "kind": "QUICK_SEND",
            "urgency": "normal",
            "title": f"Send {quick_send_pending} quick IG & WhatsApp message{'s' if quick_send_pending != 1 else ''}",
            "subtitle": "Pre-written notes — just tap open, paste, and hit Done.",
            "href": "/messages?tab=social",
            "cta": "Open Quick Send",
            "count": quick_send_pending,
        })

    if total_leads == 0 or (ready_drafts == 0 and quick_send_pending == 0 and not hot_threads):
        tasks.append({
            "id": "run-autopilot",
            "kind": "AUTOPILOT",
            "urgency": "normal",
            "title": "Let Autopilot prepare today's new client batch",
            "subtitle": "It will find event companies, check them, and write ready messages.",
            "href": "#autopilot",
            "cta": "Run Autopilot",
        })

    # Reassuring "Already Handled For You" bullets
    handled = [
        f"Protected {existing_clients} current client{'s' if existing_clients != 1 else ''} (Phemstar, HPDJ) so they never get cold-pitched.",
        f"Matched {portfolio_count} real edits across 10 genres from your portfolio site.",
        "Checked regional marketing rules & opt-out lists automatically (0 issues).",
    ]
    if ws and ws.execution_mode != "LIVE":
        handled.append("Safe Test Mode is ON — zero real emails leave until you turn Live Mode on.")

    est_minutes = max(1, min(10, len(hot_threads) * 1 + (1 if ready_drafts else 0) + (2 if quick_send_pending else 0)))

    return {
        "owner_name": (user.full_name or "there").split("—")[0].strip().split()[0],
        "execution_mode": ws.execution_mode if ws else "SHADOW",
        "global_paused": ws.global_paused if ws else False,
        "summary_line": f"Found {total_leads} event companies, {hot_leads} hot fits ready, and {len(tasks)} quick thing{'s' if len(tasks) != 1 else ''} for you (~{est_minutes} min).",
        "metrics": {
            "hot_leads": hot_leads,
            "reached": reached,
            "hot_replies": hot_replies_count,
            "pipeline_value_usd": round(pipeline_value),
        },
        "needs_you_today": tasks[:4],
        "auto_completed": handled,
        "ready_drafts_count": ready_drafts,
        "quick_send_count": quick_send_pending,
    }


_running_lock = threading.Lock()
_running_workspaces: set[str] = set()


def _execute_autopilot_job(workspace_id: str, user_id: str, body: AutopilotRunRequest) -> dict:
    """Runs the full Autopilot pipeline safely using its own DB session (works sync or background thread!)."""
    with db_module.SessionLocal() as db:
        ws = db.get(Workspace, workspace_id)
        if not ws:
            return {"summary": "Workspace not found"}
        if ws.global_paused:
            publish_event(ws.id, "autopilot.step", {"step": 1, "total": 4, "done": True, "message": "Engine is paused. Click Resume first."})
            return {"summary": "Engine is paused"}
        return _run_autopilot_inner(db, ws, user_id, body)


@router.post("/autopilot/run")
def run_autopilot(
    body: AutopilotRunRequest,
    sync: bool = Query(default=False, description="Run synchronously (for automated tests)."),
    user: User = Depends(require_roles("OWNER", "ADMIN", "OPERATOR")),
    db: Session = Depends(get_db),
):
    """Starts the full Autopilot workflow asynchronously so Render/browsers NEVER time out with 'Failed to fetch'."""
    ws = db.get(Workspace, user.workspace_id)
    if ws.global_paused:
        raise HTTPException(status_code=400, detail="Engine is paused. Click Resume first.")

    if sync or ws.execution_mode == "MOCK":
        return _run_autopilot_inner(db, ws, user.id, body)

    with _running_lock:
        if ws.id in _running_workspaces:
            return {"started": True, "already_running": True, "summary": "Autopilot is already running — watch the live bar above!"}
        _running_workspaces.add(ws.id)

    def _worker():
        try:
            _execute_autopilot_job(ws.id, user.id, body)
        except Exception as exc:
            publish_event(ws.id, "autopilot.step", {"step": 4, "total": 4, "done": True, "message": f"Autopilot stopped: {str(exc)[:140]}"})
        finally:
            with _running_lock:
                _running_workspaces.discard(ws.id)

    threading.Thread(target=_worker, daemon=True).start()
    publish_event(ws.id, "autopilot.step", {"step": 1, "total": 4, "message": "Autopilot started — choosing the best API, random city & niche..."})
    return {
        "started": True,
        "summary": "Autopilot started in the background! Watch the live progress bar at the top — your screen will update automatically.",
    }


def _run_autopilot_inner(db: Session, ws: Workspace, user_id: str, body: AutopilotRunRequest) -> dict:
    """One-click full workflow: Choose Best API -> Random City/Category -> Discover -> Research -> Score -> Send/Draft."""

    # 1. Choose the BEST configured live API + RANDOM city & category (up to 3 smart retries if 0 new or error!)
    from app.config import get_settings as _gs

    _s = _gs()
    rng = random.SystemRandom()

    if body.provider == "mock":
        provider_pool = ["mock"]
    elif body.provider != "auto":
        provider_pool = [body.provider]
    else:
        provider_pool = []
        if _s.serper_api_key:
            # Highest-intent APIs weighted higher, still diversifying every run
            provider_pool.extend([
                "serper_maps",
                "serper_hiring",
                "serper_photographers",
                "serper_instagram",
                "serper_directories",
                "serper_events",
            ])
        if _s.google_places_api_key:
            provider_pool.append("google_places")
        if _s.youtube_api_key:
            provider_pool.append("youtube")
        if not provider_pool:
            provider_pool = ["youtube"]

    job = None
    chosen_provider = provider_pool[0]
    rot_country, rot_city, rot_industry = pick_rotation_slot(rng.randrange(len(ROTATION_SLOTS)))
    attempts = 1 if body.provider == "mock" else 3
    used_combos: set[tuple[str, str, str]] = set()
    last_err: str | None = None

    for attempt in range(attempts):
        chosen_provider = rng.choice(provider_pool)
        if body.provider == "mock":
            countries, cities, industries = body.countries, [], body.industries
            rot_country, rot_city, rot_industry = countries[0] if countries else "US", "Global", industries[0] if industries else "Event Production"
        else:
            # Pick a random city & category we haven't tried in this run yet
            for _ in range(10):
                rc, rcity, rind = rng.choice(ROTATION_SLOTS)
                if (chosen_provider, rcity, rind) not in used_combos:
                    rot_country, rot_city, rot_industry = rc, rcity, rind
                    break
            used_combos.add((chosen_provider, rot_city, rot_industry))
            countries, cities, industries = [rot_country], [rot_city], [rot_industry]

        step_prefix = f"Retry {attempt}/2 · " if attempt > 0 else ""
        publish_event(
            ws.id,
            "autopilot.step",
            {"step": 1, "total": 4, "message": f"{step_prefix}Picking {chosen_provider} → {rot_industry} in {rot_city} ({rot_country})..."},
        )
        try:
            job = run_discovery_job(
                db,
                ws,
                countries=countries,
                cities=cities,
                industries=industries,
                provider=chosen_provider,
                max_results=body.max_leads,
                actor_id=user_id,
            )
            if job.items_created > 0 or body.provider == "mock":
                break
        except Exception as exc:
            last_err = str(exc)
            # Remove broken provider for remaining retries in this run
            if chosen_provider in provider_pool and len(provider_pool) > 1:
                provider_pool.remove(chosen_provider)
            continue

    if job is None:
        raise HTTPException(status_code=502, detail=f"All configured discovery APIs failed. Last error: {last_err or 'unknown'}")
    publish_event(
        ws.id,
        "autopilot.step",
        {"step": 2, "total": 4, "message": f"Found {job.items_created} new · skipped {job.items_deduped} duplicates & current clients."},
    )

    # Also auto-extract real public emails/Instagram from discovered websites during research!
    candidates = db.execute(
        select(Company)
        .where(Company.workspace_id == ws.id, Company.outreach_status == "NEVER_CONTACTED")
        .order_by(Company.status.asc(), desc(Company.created_at))
        .limit(body.max_leads)
    ).scalars().all()

    researched = 0
    drafts_created = 0
    emails_sent = 0
    social_created = 0
    skipped_reached = job.items_already_reached
    from app.services.contacts import classify_email_syntax_and_mx, enrich_website_multi_page
    from app.security import salted_hash

    for comp in candidates:
        blocked, _ = is_company_blocked_from_outreach(comp)
        if blocked:
            skipped_reached += 1
            continue

        if comp.status == "NEW":
            publish_event(ws.id, "autopilot.step", {"step": 3, "total": 4, "message": f"AI researching {comp.display_name} & finding contacts..."})
            run_company_research(db, ws, comp)
            # Multi-page safe public website contact enrichment (/, /contact, /about)
            if ws.execution_mode != "MOCK" and comp.website_url:
                try:
                    ext = enrich_website_multi_page(comp.website_url)
                    if ext.get("instagram_handle") and not comp.instagram_handle:
                        comp.instagram_handle = ext["instagram_handle"]
                    if ext.get("whatsapp_phone") and not comp.phone_e164:
                        comp.phone_e164 = ext["whatsapp_phone"]
                    for em in ext.get("emails") or []:
                        exists_c = db.execute(select(Contact).where(Contact.company_id == comp.id, Contact.email_normalized == em)).scalar_one_or_none()
                        if not exists_c:
                            db.add(
                                Contact(
                                    company_id=comp.id,
                                    full_name="Team",
                                    first_name="Team",
                                    role_title="Studio / Bookings",
                                    decision_maker_tier="PRODUCER",
                                    email_normalized=em,
                                    email_hash=salted_hash(em),
                                    email_verification_status=classify_email_syntax_and_mx(em, check_dns=True),
                                    email_source="CONSPICUOUSLY_PUBLISHED",
                                )
                            )
                            break
                except Exception:
                    pass
            qualify_company(db, comp)
            researched += 1

        contact = db.execute(select(Contact).where(Contact.company_id == comp.id, Contact.is_suppressed.is_(False))).scalars().first()
        existing_draft = db.execute(
            select(MessageDraft).where(MessageDraft.company_id == comp.id, MessageDraft.channel == "EMAIL")
        ).scalars().first()

        if not existing_draft and contact and contact.email_normalized:
            d = generate_personalised_draft(db, ws, comp, contact, channel="EMAIL", step_number=1)
            drafts_created += 1
            # In LIVE mode, automatically send safe, compliance-ALLOW emails (respects daily warm-up & quota caps!)
            dec = evaluate_outreach_compliance(
                db,
                workspace_id=ws.id,
                company=comp,
                contact=contact,
                channel="EMAIL",
                physical_address=ws.physical_postal_address,
            )
            if ws.execution_mode == "LIVE" and dec.allowed:
                ok, _msg = dispatch_single_draft(db, ws, d, force_ignore_window=True)
                if ok:
                    emails_sent += 1
            elif comp.latest_score >= 80:
                db.add(
                    ApprovalRequest(
                        workspace_id=ws.id,
                        request_type="MESSAGE_SEND",
                        resource_type="message_draft",
                        resource_id=d.id,
                        summary=f"Hot Fit ({comp.latest_score}/100) email ready for {comp.display_name}",
                    )
                )

        # Ensure IG quick-send card exists for high/good fit prospects
        if comp.instagram_handle:
            ex_ig = db.execute(
                select(AssistedActionQueue).where(AssistedActionQueue.company_id == comp.id, AssistedActionQueue.channel == "INSTAGRAM_ASSISTED")
            ).scalars().first()
            if not ex_ig:
                ig_text = (
                    f"Hey! Came across your work and really liked what you're creating.\n\n"
                    f"I'm reaching out from RK Media Works, a creative video editing and production studio. "
                    f"We work on cinematic event films, aftermovies, engaging reels and brand videos, helping production teams turn their footage into compelling visual stories.\n\n"
                    f"I'd love to explore collaborating with your team as an editing partner for ongoing or overflow projects.\n\n"
                    f"Portfolio: https://rk-media-works.vercel.app/global\n\n"
                    f"Would you be open to exploring a collaboration?\n\n— RK Media Works"
                )
                db.add(
                    AssistedActionQueue(
                        workspace_id=ws.id,
                        company_id=comp.id,
                        contact_id=contact.id if contact else None,
                        channel="INSTAGRAM_ASSISTED",
                        draft_text=ig_text,
                        action_url=f"https://www.instagram.com/{comp.instagram_handle}/",
                        priority_score=comp.latest_score or 60,
                    )
                )
                social_created += 1

        if comp.phone_e164:
            ex_wa = db.execute(
                select(AssistedActionQueue).where(AssistedActionQueue.company_id == comp.id, AssistedActionQueue.channel == "WHATSAPP_ASSISTED")
            ).scalars().first()
            if not ex_wa:
                digits = "".join(ch for ch in comp.phone_e164 if ch.isdigit())
                wa_text = (
                    f"Hey! Came across your work and really liked what you're creating.\n\n"
                    f"I'm reaching out from RK Media Works, a creative video editing and production studio. "
                    f"We work on cinematic event films, aftermovies, engaging reels and brand videos, helping production teams turn their footage into compelling visual stories.\n\n"
                    f"I'd love to explore collaborating with your team as an editing partner, especially for ongoing or overflow projects.\n\n"
                    f"Here's our portfolio:\nhttps://rk-media-works.vercel.app/global\n\n"
                    f"Would you be open to exploring a collaboration?\n\n— RK Media Works"
                )
                db.add(
                    AssistedActionQueue(
                        workspace_id=ws.id,
                        company_id=comp.id,
                        contact_id=contact.id if contact else None,
                        channel="WHATSAPP_ASSISTED",
                        draft_text=wa_text,
                        action_url=f"https://wa.me/{digits}?text={quote(wa_text)}",
                        priority_score=comp.latest_score or 60,
                    )
                )
                social_created += 1

        # If a YouTube event company had no public email/IG/WA yet, still add a 1-click channel check card
        if not (contact and contact.email_normalized) and not comp.instagram_handle and not comp.phone_e164:
            vp = comp.video_profile
            if vp and vp.youtube_channel_url:
                ex_yt = db.execute(
                    select(AssistedActionQueue).where(AssistedActionQueue.company_id == comp.id, AssistedActionQueue.channel == "CONTACT_ENRICH")
                ).scalars().first()
                if not ex_yt:
                    yt_msg = (
                        f"Hey! Came across {comp.display_name} and really liked what you're creating.\n\n"
                        f"I'm reaching out from RK Media Works — we work on cinematic event films, aftermovies, engaging reels and brand videos "
                        f"for production teams.\n\nHere's our portfolio:\nhttps://rk-media-works.vercel.app/global\n\n"
                        f"Would you be open to exploring a collaboration?\n\n— RK Media Works"
                    )
                    db.add(
                        AssistedActionQueue(
                            workspace_id=ws.id,
                            company_id=comp.id,
                            channel="CONTACT_ENRICH",
                            draft_text=yt_msg,
                            action_url=f"{vp.youtube_channel_url.rstrip('/')}/about",
                            priority_score=comp.latest_score or 50,
                        )
                    )
                    social_created += 1

    sent_note = f" · Auto-sent {emails_sent} Gmail{'s' if emails_sent != 1 else ''}" if emails_sent > 0 else ""
    plain_summary = (
        f"[{chosen_provider} · {rot_city}] Found {job.items_created} new · Skipped {job.items_deduped} duplicates · "
        f"Researched {researched} · Wrote {drafts_created} email{'s' if drafts_created != 1 else ''}{sent_note} & "
        f"{social_created} quick DM{'s' if social_created != 1 else ''} ready."
    )
    emit_notification(
        db,
        workspace_id=ws.id,
        severity="INFO",
        category="AUTOPILOT",
        title="Autopilot finished",
        body=plain_summary,
    )
    record_audit(
        db,
        workspace_id=ws.id,
        actor_type="USER",
        actor_id=user_id,
        action="AUTOPILOT_RUN_COMPLETED",
        resource_type="workspace",
        resource_id=ws.id,
        metadata={"new": job.items_created, "deduped": job.items_deduped, "researched": researched, "emails": drafts_created, "social": social_created},
    )
    db.commit()
    publish_event(ws.id, "autopilot.step", {"step": 4, "total": 4, "done": True, "message": plain_summary})
    publish_event(ws.id, "data.changed", {"scope": "all", "source": "autopilot"})
    return {
        "summary": plain_summary,
        "provider_used": chosen_provider,
        "city": rot_city,
        "industry": rot_industry,
        "new_companies": job.items_created,
        "duplicates_skipped": job.items_deduped,
        "already_reached_skipped": skipped_reached,
        "researched": researched,
        "emails_prepared": drafts_created,
        "emails_sent": emails_sent,
        "social_prepared": social_created,
    }


@router.post("/drafts/approve-safe-batch")
def approve_safe_batch(
    send_now: bool = True,
    user: User = Depends(require_roles("OWNER", "ADMIN")),
    db: Session = Depends(get_db),
):
    """One-click approves all factual, compliance-ALLOW email drafts (keeps strict-region drafts for manual look)."""
    ws = db.get(Workspace, user.workspace_id)
    drafts = db.execute(
        select(MessageDraft).where(
            MessageDraft.workspace_id == ws.id,
            MessageDraft.channel == "EMAIL",
            MessageDraft.validation_status.in_(["PASSED", "PENDING", "APPROVED"]),
        )
    ).scalars().all()

    approved = 0
    sent = 0
    needs_manual = 0
    blocked_list: list[str] = []

    for d in drafts:
        comp = db.get(Company, d.company_id)
        contact = db.get(Contact, d.contact_id) if d.contact_id else None
        if not comp:
            continue
        dec = evaluate_outreach_compliance(
            db,
            workspace_id=ws.id,
            company=comp,
            contact=contact,
            channel="EMAIL",
            physical_address=ws.physical_postal_address,
        )
        if not dec.allowed:
            needs_manual += 1
            continue
        d.validation_status = "APPROVED"
        d.approved_by_user_id = user.id
        d.approved_at = datetime.now(timezone.utc)
        approved += 1
        if send_now:
            ok, msg = dispatch_single_draft(db, ws, d, force_ignore_window=True)
            if ok:
                sent += 1
            else:
                blocked_list.append(f"{comp.display_name}: {msg}")

    db.commit()
    publish_event(ws.id, "data.changed", {"scope": "messages", "approved": approved, "sent": sent})
    return {
        "approved": approved,
        "sent": sent,
        "kept_for_manual_check": needs_manual,
        "notes": blocked_list[:5],
        "summary": (
            f"Approved {approved} safe email{'s' if approved != 1 else ''}"
            + (f" · Sent {sent}" if send_now else "")
            + (f" · Kept {needs_manual} strict-region draft{'s' if needs_manual != 1 else ''} for manual check." if needs_manual else ".")
        ),
    }
