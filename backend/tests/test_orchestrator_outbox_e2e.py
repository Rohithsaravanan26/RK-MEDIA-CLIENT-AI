from __future__ import annotations

from sqlalchemy import select

from app.models import Campaign, CampaignEnrollment, Company, Contact, OutboxEvent
from app.services.compliance import is_suppressed
from app.services.orchestrator import (
    drain_outbox_tick,
    enroll_company_in_campaign,
    enqueue_outbox_event,
    process_inbound_reply,
)


def test_outbox_idempotency_and_unsubscribe_cancellation(test_db):
    db, ws = test_db
    # Verify idempotency key rejects duplicate event
    ev1 = enqueue_outbox_event(db, workspace_id=ws.id, event_type="NOOP", idempotency_key="uniq-key-1", payload={})
    ev2 = enqueue_outbox_event(db, workspace_id=ws.id, event_type="NOOP", idempotency_key="uniq-key-1", payload={})
    assert ev1 is not None and ev2 is None

    # Test reply -> cancels pending enrollments & adds suppression
    comp = db.execute(select(Company).where(Company.country_code == "US", Company.outreach_status == "NEVER_CONTACTED")).scalars().first()
    camp = db.execute(select(Campaign)).scalars().first()
    ok, _reason, en = enroll_company_in_campaign(db, ws, camp, comp)
    assert ok and en is not None

    contact = db.get(Contact, en.contact_id)
    res = process_inbound_reply(db, ws, company=comp, from_email=contact.email_normalized, subject="Re: reels", body_text="Please unsubscribe me from this list.")
    assert res["classification"] == "UNSUBSCRIBE"
    assert res["cancelled_enrollments"] >= 1
    sup, _ = is_suppressed(db, ws.id, email=contact.email_normalized)
    assert sup

    en_refreshed = db.get(CampaignEnrollment, en.id)
    assert en_refreshed.state == "OPTED_OUT"

    # Global pause halts outbox draining
    ws.global_paused = True
    tick = drain_outbox_tick(db, ws)
    assert tick["skipped"] is True and tick["reason"] == "global_paused"
