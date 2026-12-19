from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agents.conversation_agent import classify_inbound_reply
from app.agents.personalisation_agent import generate_personalised_draft
from app.audit import record_audit
from app.config import get_settings
from app.integrations.gmail import ensure_fresh_gmail_token, send_via_gmail_api
from app.integrations.mocks import mock_send_email
from app.models import (
    ApprovalRequest,
    Campaign,
    CampaignEnrollment,
    CampaignStep,
    Company,
    ConnectedAccount,
    Contact,
    DealStageHistory,
    Message,
    MessageDraft,
    OutboxEvent,
    PipelineDeal,
    Thread,
    Workspace,
)
from app.security import create_unsubscribe_token, decrypt_secret, salted_hash
from app.services.compliance import add_suppression, evaluate_outreach_compliance
from app.services.notifications import emit_notification
from app.services.outreach_ledger import is_company_blocked_from_outreach, mark_company_reached
from app.services.rate_limit import check_account_quota, consume_quota, record_account_failure, record_account_success


def is_within_local_send_window(tz_name: str, window: dict[str, Any] | None = None, now_utc: datetime | None = None) -> bool:
    cfg = window or {"days": [0, 1, 2, 3, 4], "start_hour": 9, "end_hour": 12, "skip_weekends": True}
    dt = now_utc or datetime.now(timezone.utc)
    try:
        local = dt.astimezone(ZoneInfo(tz_name or "UTC"))
    except Exception:
        local = dt
    if cfg.get("skip_weekends", True) and local.weekday() >= 5:
        return False
    allowed_days = cfg.get("days", [0, 1, 2, 3, 4])
    if local.weekday() not in allowed_days:
        return False
    return int(cfg.get("start_hour", 9)) <= local.hour < int(cfg.get("end_hour", 17))


def enqueue_outbox_event(
    db: Session,
    *,
    workspace_id: str,
    event_type: str,
    idempotency_key: str,
    payload: dict[str, Any],
    run_at: datetime | None = None,
) -> OutboxEvent | None:
    existing = db.execute(select(OutboxEvent).where(OutboxEvent.idempotency_key == idempotency_key)).scalar_one_or_none()
    if existing:
        return None
    ev = OutboxEvent(
        workspace_id=workspace_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        payload_json=payload,
        status="PENDING",
        next_retry_at=run_at or datetime.now(timezone.utc),
    )
    db.add(ev)
    try:
        db.flush()
        return ev
    except IntegrityError:
        db.rollback()
        return None


def cancel_pending_followups_for_company(db: Session, company_id: str, reason: str, new_state: str = "PAUSED_REPLY") -> int:
    enrolls = db.execute(
        select(CampaignEnrollment).where(
            CampaignEnrollment.company_id == company_id,
            CampaignEnrollment.state.in_(["QUEUED", "AWAITING_APPROVAL", "ACTIVE"]),
        )
    ).scalars().all()
    for en in enrolls:
        en.state = new_state
        en.stop_reason = reason
        en.next_action_at = None
    db.flush()
    return len(enrolls)


def enroll_company_in_campaign(db: Session, workspace: Workspace, campaign: Campaign, company: Company) -> tuple[bool, str, CampaignEnrollment | None]:
    blocked, reason = is_company_blocked_from_outreach(company)
    if blocked:
        return False, reason, None

    contact = db.execute(select(Contact).where(Contact.company_id == company.id, Contact.is_suppressed.is_(False))).scalars().first()
    if not contact:
        return False, "No eligible non-suppressed contact found", None

    # Prevent active enrollment in multiple cold campaigns simultaneously
    active_other = db.execute(
        select(CampaignEnrollment).where(
            CampaignEnrollment.contact_id == contact.id,
            CampaignEnrollment.state.in_(["QUEUED", "AWAITING_APPROVAL", "ACTIVE"]),
        )
    ).scalar_one_or_none()
    if active_other:
        return False, "Contact already active in another campaign", None

    comp_decision = evaluate_outreach_compliance(
        db,
        workspace_id=workspace.id,
        company=company,
        contact=contact,
        channel=campaign.channel,
        lia_assessment_id=campaign.lia_assessment_id,
        physical_address=workspace.physical_postal_address,
    )
    if comp_decision.decision == "BLOCK":
        return False, f"Compliance BLOCK: {'; '.join(comp_decision.reasons)}", None

    init_state = "AWAITING_APPROVAL" if (comp_decision.decision == "OWNER_REVIEW" or workspace.execution_mode == "SHADOW") else "ACTIVE"
    enrollment = CampaignEnrollment(
        campaign_id=campaign.id,
        company_id=company.id,
        contact_id=contact.id,
        state=init_state,
        current_step=1,
        next_action_at=datetime.now(timezone.utc),
    )
    db.add(enrollment)
    db.flush()

    draft = generate_personalised_draft(
        db,
        workspace,
        company,
        contact,
        channel=campaign.channel,
        step_number=1,
        offer_angle=campaign.offer_angle,
        enrollment_id=enrollment.id,
        tracking_token=enrollment.tracking_token,
    )

    if init_state == "AWAITING_APPROVAL":
        db.add(
            ApprovalRequest(
                workspace_id=workspace.id,
                request_type="MESSAGE_SEND",
                resource_type="message_draft",
                resource_id=draft.id,
                summary=f"[{comp_decision.decision}] {company.display_name} ({company.country_code}) — {draft.subject}",
            )
        )
        return True, f"Enrolled in AWAITING_APPROVAL ({'; '.join(comp_decision.reasons)})", enrollment

    enqueue_outbox_event(
        db,
        workspace_id=workspace.id,
        event_type="DISPATCH_ENROLLMENT_STEP",
        idempotency_key=f"send:{campaign.id}:{enrollment.id}:step1",
        payload={"enrollment_id": enrollment.id, "draft_id": draft.id, "step_number": 1},
    )
    return True, "Enrolled & queued for dispatch", enrollment


def dispatch_single_draft(db: Session, workspace: Workspace, draft: MessageDraft, *, force_ignore_window: bool = False) -> tuple[bool, str]:
    """Re-checks kill-switch, compliance, suppression, anti-repeat, quota, and window immediately before sending."""
    if workspace.global_paused:
        return False, "Global kill-switch is active"

    company = db.get(Company, draft.company_id)
    contact = db.get(Contact, draft.contact_id) if draft.contact_id else None
    enrollment = db.get(CampaignEnrollment, draft.enrollment_id) if draft.enrollment_id else None
    campaign = db.get(Campaign, enrollment.campaign_id) if enrollment else None

    if not company:
        return False, "Company not found"
    if enrollment and enrollment.state in ("OPTED_OUT", "BOUNCED", "PAUSED_REPLY", "PAUSED_MEETING", "STOPPED_COMPLIANCE"):
        return False, f"Enrollment halted ({enrollment.state})"

    # If step 1 and already reached via another channel recently, prevent double outreach
    if draft.step_number == 1:
        blocked, b_reason = is_company_blocked_from_outreach(company)
        if blocked:
            return False, f"Anti-repeat lock: {b_reason}"

    comp_decision = evaluate_outreach_compliance(
        db,
        workspace_id=workspace.id,
        company=company,
        contact=contact,
        channel=draft.channel,
        lia_assessment_id=campaign.lia_assessment_id if campaign else None,
        physical_address=workspace.physical_postal_address,
    )
    if not comp_decision.allowed and draft.validation_status != "APPROVED":
        return False, f"Compliance {comp_decision.decision}: {'; '.join(comp_decision.reasons)}"

    if not force_ignore_window and workspace.execution_mode == "LIVE" and campaign:
        if not is_within_local_send_window(company.timezone, campaign.send_window_json):
            return False, f"Outside prospect local send window ({company.timezone})"

    if draft.channel != "EMAIL":
        return False, "Non-email channels use Owner-Assisted Queue (never auto-sent cold)."

    account = db.execute(
        select(ConnectedAccount).where(
            ConnectedAccount.workspace_id == workspace.id,
            ConnectedAccount.provider == "gmail",
            ConnectedAccount.status.in_(["ACTIVE", "WARMING"]),
        )
    ).scalars().first()
    if not account:
        return False, "No active Gmail sending account connected"

    quota = check_account_quota(db, account)
    if not quota.allowed:
        return False, quota.reason

    # Unsubscribe link (RFC 8058)
    s = get_settings()
    email_to = contact.email_normalized if contact else ""
    token = create_unsubscribe_token(workspace.id, salted_hash(email_to))
    unsub_url = f"{s.public_base_url.rstrip('/')}/unsubscribe/{token}"
    body_final = draft.body_text
    if unsub_url not in body_final:
        body_final = f"{body_final}\n\nOne-click unsubscribe: {unsub_url}"

    # Dispatch: MOCK is pytest-only; SHADOW approves safely without faking SENT; LIVE sends via real Gmail OAuth!
    if workspace.execution_mode == "SHADOW":
        draft.validation_status = "APPROVED"
        db.flush()
        return True, "Approved safely (Safe Test Mode — switch to Live Mode in Setup & Tools to send via Gmail)"
    if workspace.execution_mode == "MOCK":
        send_res = mock_send_email(email_to, draft.subject, body_final)
    else:
        access_token, _changed = ensure_fresh_gmail_token(account)
        if not access_token:
            return False, "Gmail OAuth access_token missing — reconnect Gmail in Setup & Tools → Connections"
        send_res = send_via_gmail_api(
            access_token=access_token,
            from_addr=account.account_identifier,
            to_addr=email_to,
            subject=draft.subject,
            body_text=body_final,
            unsubscribe_url=unsub_url,
        )

    if not send_res.ok:
        opened = record_account_failure(db, account, send_res.error or "send_failed")
        if opened:
            emit_notification(
                db,
                workspace_id=workspace.id,
                severity="CRITICAL",
                category="ACCOUNT_FAILURE",
                title=f"Circuit breaker opened on {account.account_identifier}",
                body=f"Paused for cooldown after repeated errors: {send_res.error}",
                push_telegram=True,
            )
        return False, send_res.error or "Send failed"

    record_account_success(db, account)
    consume_quota(db, workspace.id, account.id, action="SEND", units=1)

    # Thread & message record
    thread = Thread(
        workspace_id=workspace.id,
        company_id=company.id,
        contact_id=contact.id if contact else None,
        channel="EMAIL",
        external_thread_id=send_res.thread_id,
        subject=draft.subject,
        latest_classification="OTHER",
        last_message_at=datetime.now(timezone.utc),
    )
    db.add(thread)
    db.flush()

    db.add(
        Message(
            thread_id=thread.id,
            enrollment_id=enrollment.id if enrollment else None,
            connected_account_id=account.id,
            direction="OUTBOUND",
            channel="EMAIL",
            external_message_id=send_res.external_message_id or f"msg-{draft.id}",
            from_addr=account.account_identifier,
            to_addr=email_to,
            subject=draft.subject,
            body_text=body_final,
            delivery_status="SENT",
        )
    )
    draft.validation_status = "SENT"

    # Cross-channel anti-repeat ledger update!
    mark_company_reached(
        db,
        workspace_id=workspace.id,
        company=company,
        channel="EMAIL",
        source="CAMPAIGN" if campaign else "MANUAL_DRAFT",
        contact_id=contact.id if contact else None,
        external_ref=send_res.external_message_id,
        outcome="SENT",
    )

    # Schedule next follow-up if campaign has another step
    if enrollment and campaign:
        next_step = next((st for st in campaign.steps if st.step_number == draft.step_number + 1), None)
        if next_step:
            enrollment.current_step = next_step.step_number
            enrollment.next_action_at = datetime.now(timezone.utc) + timedelta(days=max(next_step.delay_business_days, 1))
            enrollment.state = "ACTIVE"
        else:
            enrollment.state = "COMPLETED"
            enrollment.next_action_at = None

    # Ensure pipeline deal exists in CONTACTED stage
    deal = db.execute(select(PipelineDeal).where(PipelineDeal.workspace_id == workspace.id, PipelineDeal.company_id == company.id)).scalars().first()
    if not deal:
        deal = PipelineDeal(
            workspace_id=workspace.id,
            company_id=company.id,
            primary_contact_id=contact.id if contact else None,
            title=f"{company.display_name} — Short-Form Reels",
            stage="CONTACTED",
            video_volume_estimate=5,
            estimated_monthly_value_usd=375.0,
            package_name="Viral 5-Pack Bundle ($375)",
        )
        db.add(deal)
        db.flush()
        db.add(DealStageHistory(deal_id=deal.id, from_stage=None, to_stage="CONTACTED", actor_type="SYSTEM", reason="First outreach dispatched"))
    elif deal.stage in ("DISCOVERED", "QUALIFIED"):
        old = deal.stage
        deal.stage = "CONTACTED"
        db.add(DealStageHistory(deal_id=deal.id, from_stage=old, to_stage="CONTACTED", actor_type="SYSTEM", reason="First outreach dispatched"))

    record_audit(
        db,
        workspace_id=workspace.id,
        action="EMAIL_DISPATCHED",
        resource_type="message_draft",
        resource_id=draft.id,
        metadata={"company": company.display_name, "mocked": send_res.mocked, "step": draft.step_number},
    )
    db.flush()
    return True, "Sent (mocked)" if send_res.mocked else "Sent via Gmail API"


def process_inbound_reply(
    db: Session,
    workspace: Workspace,
    *,
    company: Company,
    from_email: str,
    subject: str,
    body_text: str,
    channel: str = "EMAIL",
) -> dict[str, Any]:
    """Classifies inbound reply, cancels pending follow-ups immediately, processes opt-outs & alerts owner."""
    cls_res = classify_inbound_reply(body_text, subject, execution_mode=workspace.execution_mode)
    cls = cls_res["classification"]
    contact = db.execute(select(Contact).where(Contact.company_id == company.id, Contact.email_normalized == from_email.lower())).scalar_one_or_none()

    thread = db.execute(select(Thread).where(Thread.workspace_id == workspace.id, Thread.company_id == company.id, Thread.channel == channel)).scalars().first()
    if not thread:
        thread = Thread(
            workspace_id=workspace.id,
            company_id=company.id,
            contact_id=contact.id if contact else None,
            channel=channel,
            subject=subject,
        )
        db.add(thread)
        db.flush()

    thread.latest_classification = cls
    thread.sentiment_score = cls_res["sentiment"]
    thread.suggested_reply = cls_res["suggested_reply"]
    thread.requires_owner_action = cls_res["requires_owner_action"]
    thread.unread_count += 1
    thread.last_message_at = datetime.now(timezone.utc)

    db.add(
        Message(
            thread_id=thread.id,
            direction="INBOUND",
            channel=channel,
            from_addr=from_email.lower(),
            to_addr="inbox@rkmediaworks",
            subject=subject,
            body_text=body_text,
            classification_json=cls_res,
            delivery_status="DELIVERED",
        )
    )

    # Always cancel pending follow-ups on ANY reply
    if cls == "UNSUBSCRIBE":
        cancelled = cancel_pending_followups_for_company(db, company.id, "UNSUBSCRIBE_REPLY", new_state="OPTED_OUT")
        add_suppression(db, workspace.id, scope="EMAIL_HASH", raw_value=from_email, reason="UNSUBSCRIBE", source="REPLY")
        mark_company_reached(db, workspace_id=workspace.id, company=company, channel=channel, direction="INBOUND", outcome="OPTED_OUT")
        emit_notification(db, workspace_id=workspace.id, severity="WARNING", category="COMPLIANCE", title=f"Opt-out processed: {company.display_name}", body="Added to permanent suppression list; all follow-ups cancelled immediately.")
    elif cls == "BOUNCE":
        cancelled = cancel_pending_followups_for_company(db, company.id, "HARD_BOUNCE", new_state="BOUNCED")
        add_suppression(db, workspace.id, scope="EMAIL_HASH", raw_value=from_email, reason="BOUNCE_HARD", source="BOUNCE")
        mark_company_reached(db, workspace_id=workspace.id, company=company, channel=channel, direction="INBOUND", outcome="BOUNCED")
    elif cls == "NOT_INTERESTED":
        cancelled = cancel_pending_followups_for_company(db, company.id, "NOT_INTERESTED", new_state="PAUSED_REPLY")
        mark_company_reached(db, workspace_id=workspace.id, company=company, channel=channel, direction="INBOUND", outcome="REPLIED", new_status="DO_NOT_CONTACT")
    else:
        cancelled = cancel_pending_followups_for_company(db, company.id, f"REPLY_{cls}", new_state="PAUSED_REPLY")
        mark_company_reached(db, workspace_id=workspace.id, company=company, channel=channel, direction="INBOUND", outcome="REPLIED")
        if cls in ("INTERESTED", "PRICING_REQUEST", "PORTFOLIO_REQUEST", "MEETING_REQUEST"):
            deal = db.execute(select(PipelineDeal).where(PipelineDeal.workspace_id == workspace.id, PipelineDeal.company_id == company.id)).scalars().first()
            target_stage = "MEETING_BOOKED" if cls == "MEETING_REQUEST" else "INTERESTED"
            if deal and deal.stage not in ("WON", "LOST"):
                old = deal.stage
                deal.stage = target_stage
                db.add(DealStageHistory(deal_id=deal.id, from_stage=old, to_stage=target_stage, actor_type="AGENT", reason=f"Reply classified as {cls}"))
            emit_notification(
                db,
                workspace_id=workspace.id,
                severity="OPPORTUNITY",
                category=cls,
                title=f"Hot reply ({cls}): {company.display_name}",
                body=f"{cls_res['summary']}\n\n\"{body_text[:220]}\"",
                entity_ref={"thread_id": thread.id, "company_id": company.id},
                push_telegram=True,
            )

    db.flush()
    return {"thread_id": thread.id, "classification": cls, "cancelled_enrollments": cancelled, "requires_owner_action": cls_res["requires_owner_action"]}


def drain_outbox_tick(db: Session, workspace: Workspace, batch_size: int = 20) -> dict[str, Any]:
    """Drains due transactional outbox events safely (invoked by cron-job.org signed tick or Celery)."""
    if workspace.global_paused:
        return {"skipped": True, "reason": "global_paused", "processed": 0}

    now = datetime.now(timezone.utc)
    q = (
        select(OutboxEvent)
        .where(
            OutboxEvent.workspace_id == workspace.id,
            OutboxEvent.status == "PENDING",
            OutboxEvent.next_retry_at <= now,
        )
        .order_by(OutboxEvent.created_at.asc())
        .limit(batch_size)
    )
    if db.bind and db.bind.dialect.name == "postgresql":
        q = q.with_for_update(skip_locked=True)

    events = db.execute(q).scalars().all()
    done = 0
    failed = 0
    for ev in events:
        ev.status = "PROCESSING"
        ev.attempts += 1
        db.flush()
        try:
            if ev.event_type == "DISPATCH_ENROLLMENT_STEP":
                draft = db.get(MessageDraft, ev.payload_json.get("draft_id"))
                if draft and draft.validation_status not in ("SENT", "REJECTED"):
                    ok, msg = dispatch_single_draft(db, workspace, draft)
                    if not ok:
                        raise RuntimeError(msg)
            ev.status = "DONE"
            ev.last_error = None
            done += 1
        except Exception as exc:
            ev.last_error = str(exc)[:300]
            if ev.attempts >= ev.max_attempts:
                ev.status = "DEAD_LETTER"
            else:
                ev.status = "PENDING"
                ev.next_retry_at = now + timedelta(minutes=5 * ev.attempts)
            failed += 1
        db.flush()

    return {"skipped": False, "processed": done, "failed": failed}
