from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.models import Company, Contact, OutreachLedger, Workspace


def mark_company_reached(
    db: Session,
    *,
    workspace_id: str,
    company: Company,
    channel: str,
    source: str = "CAMPAIGN",
    contact_id: str | None = None,
    direction: str = "OUTBOUND",
    outcome: str = "SENT",
    new_status: str | None = None,
    external_ref: str | None = None,
    notes: str | None = None,
    cooldown_days: int | None = None,
    actor_id: str = "system",
) -> OutreachLedger:
    """Records a touchpoint across ANY channel and locks the ENTIRE company against repeat outreach."""
    now = datetime.now(timezone.utc)
    ws = db.get(Workspace, workspace_id)
    cd_days = cooldown_days if cooldown_days is not None else (ws.recontact_cooldown_days if ws else 90)

    entry = OutreachLedger(
        workspace_id=workspace_id,
        company_id=company.id,
        contact_id=contact_id,
        channel=channel,
        direction=direction,
        source=source,
        external_ref=external_ref,
        outcome=outcome,
        notes=notes,
        contacted_at=now,
    )
    db.add(entry)

    if direction == "OUTBOUND":
        company.touch_count = (company.touch_count or 0) + 1
        company.last_contacted_at = now
        company.last_contacted_channel = channel

    if new_status:
        company.outreach_status = new_status
    elif outcome in ("OPTED_OUT", "BOUNCED"):
        company.outreach_status = "DO_NOT_CONTACT"
        company.cooldown_until = None
    elif direction == "INBOUND" or outcome in ("REPLIED", "BOOKED"):
        company.outreach_status = "IN_CONVERSATION"
    elif company.outreach_status not in ("EXISTING_CLIENT", "DO_NOT_CONTACT", "IN_CONVERSATION"):
        company.outreach_status = "ALREADY_REACHED"
        company.cooldown_until = now + timedelta(days=cd_days)

    record_audit(
        db,
        workspace_id=workspace_id,
        actor_id=actor_id,
        action="OUTREACH_LEDGER_RECORDED",
        resource_type="company",
        resource_id=company.id,
        policy_decision=company.outreach_status,
        metadata={"channel": channel, "direction": direction, "outcome": outcome, "touch_count": company.touch_count},
    )
    db.flush()
    return entry


def is_company_blocked_from_outreach(company: Company) -> tuple[bool, str]:
    now = datetime.now(timezone.utc)
    if company.outreach_status == "EXISTING_CLIENT":
        return True, "Existing client — never cold pitch"
    if company.outreach_status == "DO_NOT_CONTACT":
        return True, "Do Not Contact / suppressed"
    if company.outreach_status == "IN_CONVERSATION":
        return True, "Already in active conversation"
    if company.outreach_status in ("ALREADY_REACHED", "COOLDOWN"):
        if company.cooldown_until:
            until = company.cooldown_until if company.cooldown_until.tzinfo else company.cooldown_until.replace(tzinfo=timezone.utc)
            if until > now:
                return True, f"Already reached via {company.last_contacted_channel or 'previous touch'} (cooldown until {until.date().isoformat()})"
            return False, "Cooldown expired — eligible for re-engagement"
        return True, f"Already reached via {company.last_contacted_channel or 'previous touch'}"
    return False, "ok"


def normalize_domain(url_or_domain: str | None) -> str | None:
    if not url_or_domain:
        return None
    s = url_or_domain.strip().lower()
    for prefix in ("https://", "http://"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    s = s.split("/", 1)[0].split("?", 1)[0].split(":", 1)[0]
    if s.startswith("www."):
        s = s[4:]
    return s or None


def normalize_ig(handle: str | None) -> str | None:
    if not handle:
        return None
    s = handle.strip().lower()
    for prefix in ("https://instagram.com/", "https://www.instagram.com/", "http://instagram.com/"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    s = s.lstrip("@").split("/", 1)[0].split("?", 1)[0].strip()
    return s or None


def import_already_reached_csv(db: Session, workspace_id: str, csv_text: str, actor_id: str = "owner") -> dict[str, Any]:
    """Bulk-imports existing clients or past manual IG/WhatsApp/Email contacts to stop repeat outreach."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    imported = 0
    matched = 0
    for row in reader:
        name = (row.get("company_name") or row.get("name") or "").strip()
        domain = normalize_domain(row.get("domain") or row.get("website"))
        ig = normalize_ig(row.get("instagram") or row.get("ig_handle"))
        email = (row.get("email") or "").strip().lower()
        channel = (row.get("channel") or "MANUAL_IMPORT").strip().upper()
        status_label = (row.get("status") or "ALREADY_REACHED").strip().upper()
        if status_label not in ("ALREADY_REACHED", "EXISTING_CLIENT", "DO_NOT_CONTACT", "COOLDOWN"):
            status_label = "ALREADY_REACHED"
        notes = (row.get("notes") or "").strip()
        if not name and not domain and not ig:
            continue

        company = None
        if domain:
            company = db.execute(select(Company).where(Company.workspace_id == workspace_id, Company.canonical_domain == domain)).scalar_one_or_none()
        if not company and ig:
            company = db.execute(select(Company).where(Company.workspace_id == workspace_id, Company.instagram_handle == ig)).scalar_one_or_none()
        if not company and name:
            company = db.execute(select(Company).where(Company.workspace_id == workspace_id, Company.display_name.ilike(name))).scalar_one_or_none()

        if company:
            matched += 1
        else:
            company = Company(
                workspace_id=workspace_id,
                legal_name=name or domain or ig or "Imported Company",
                display_name=name or domain or ig or "Imported Company",
                canonical_domain=domain,
                website_url=f"https://{domain}" if domain else None,
                instagram_handle=ig,
                country_code=(row.get("country") or "US").upper()[:2],
                source_attribution="csv_already_reached",
                status="SUPPRESSED" if status_label in ("DO_NOT_CONTACT", "EXISTING_CLIENT") else "NEW",
                outreach_status=status_label,
                notes=notes,
            )
            db.add(company)
            db.flush()
            imported += 1

        contact_id = None
        if email:
            existing_c = db.execute(select(Contact).where(Contact.company_id == company.id, Contact.email_normalized == email)).scalar_one_or_none()
            if not existing_c:
                from app.security import salted_hash

                existing_c = Contact(
                    company_id=company.id,
                    full_name=row.get("contact_name") or "Past Contact",
                    first_name=(row.get("contact_name") or "Team").split()[0],
                    email_normalized=email,
                    email_hash=salted_hash(email),
                    email_source="MANUAL",
                )
                db.add(existing_c)
                db.flush()
            contact_id = existing_c.id

        mark_company_reached(
            db,
            workspace_id=workspace_id,
            company=company,
            channel=channel,
            source="CSV_PAST_CLIENT",
            contact_id=contact_id,
            new_status=status_label,
            notes=notes or f"Imported via past-reached CSV ({status_label})",
            actor_id=actor_id,
        )
    return {"created": imported, "updated_existing": matched, "total_processed": imported + matched}
