from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.config import POLICY_DIR
from app.models import (
    CampaignEnrollment,
    Company,
    ConsentRecord,
    Contact,
    LIAssessment,
    SuppressionEntry,
)
from app.security import mask_email, salted_hash

EU_MEMBERS = {
    "AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU",
    "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
}


def load_policy_packs() -> dict[str, dict[str, Any]]:
    packs: dict[str, dict[str, Any]] = {}
    if POLICY_DIR.exists():
        for path in sorted(POLICY_DIR.glob("*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            code = str(data.get("country_code", path.stem)).upper()
            packs[code] = data
    return packs


def get_policy_for_country(country_code: str) -> dict[str, Any]:
    code = (country_code or "US").upper()
    if code == "GB":
        code = "UK"
    if code in EU_MEMBERS:
        code = "EU"
    packs = load_policy_packs()
    if code in packs:
        return packs[code]
    return {
        "country_code": code,
        "version": "2026.1-fallback",
        "regime": "CONSERVATIVE_DEFAULT",
        "default_action": "OWNER_REVIEW_REQUIRED",
        "require_lia": True,
        "require_physical_address": True,
        "require_unsubscribe_header": True,
        "allowed_email_sources": ["OPT_IN", "CONSPICUOUSLY_PUBLISHED"],
        "entity_rules": {"CORPORATE": "OWNER_REVIEW_REQUIRED", "SOLE_TRADER": "REQUIRE_OPT_IN", "UNKNOWN": "OWNER_REVIEW_REQUIRED"},
        "strict_owner_review": True,
        "notes": "Unknown region defaults to conservative owner review.",
    }


def is_suppressed(
    db: Session,
    workspace_id: str,
    email: str | None = None,
    domain: str | None = None,
    phone: str | None = None,
) -> tuple[bool, str | None]:
    checks: list[tuple[str, str]] = []
    if email:
        checks.append(("EMAIL_HASH", salted_hash(email)))
        if "@" in email:
            checks.append(("DOMAIN", salted_hash(email.split("@", 1)[1])))
    if domain:
        norm = domain.lower().replace("www.", "").strip("/")
        checks.append(("DOMAIN", salted_hash(norm)))
    if phone:
        checks.append(("PHONE_HASH", salted_hash(phone)))

    for scope, val_hash in checks:
        row = db.execute(
            select(SuppressionEntry).where(
                SuppressionEntry.workspace_id == workspace_id,
                SuppressionEntry.scope == scope,
                SuppressionEntry.value_hash == val_hash,
            )
        ).scalar_one_or_none()
        if row:
            return True, f"{scope}:{row.reason}"
    return False, None


def add_suppression(
    db: Session,
    workspace_id: str,
    *,
    scope: str,
    raw_value: str,
    reason: str = "UNSUBSCRIBE",
    source: str = "SYSTEM",
    permanent: bool = True,
) -> SuppressionEntry:
    value_hash = salted_hash(raw_value)
    existing = db.execute(
        select(SuppressionEntry).where(
            SuppressionEntry.workspace_id == workspace_id,
            SuppressionEntry.scope == scope,
            SuppressionEntry.value_hash == value_hash,
        )
    ).scalar_one_or_none()
    if existing:
        return existing

    hint = mask_email(raw_value) if scope == "EMAIL_HASH" else (raw_value[:3] + "***" if len(raw_value) > 3 else "***")
    entry = SuppressionEntry(
        workspace_id=workspace_id,
        scope=scope,
        value_hash=value_hash,
        display_hint=hint,
        reason=reason,
        source=source,
        permanent=permanent,
    )
    db.add(entry)
    db.flush()

    # Cancel active enrollments & mark matching contacts/companies
    if scope == "EMAIL_HASH":
        contacts = db.execute(select(Contact).where(Contact.email_hash == value_hash)).scalars().all()
        for c in contacts:
            c.is_suppressed = True
            enrolls = db.execute(
                select(CampaignEnrollment).where(
                    CampaignEnrollment.contact_id == c.id,
                    CampaignEnrollment.state.in_(["QUEUED", "AWAITING_APPROVAL", "ACTIVE"]),
                )
            ).scalars().all()
            for en in enrolls:
                en.state = "OPTED_OUT" if reason == "UNSUBSCRIBE" else "STOPPED_COMPLIANCE"
                en.stop_reason = f"SUPPRESSED:{reason}"
                en.next_action_at = None
            comp = db.get(Company, c.company_id)
            if comp and comp.outreach_status != "EXISTING_CLIENT":
                comp.outreach_status = "DO_NOT_CONTACT"
                comp.status = "SUPPRESSED"

    record_audit(
        db,
        workspace_id=workspace_id,
        action="SUPPRESSION_ADDED",
        resource_type="suppression",
        resource_id=entry.id,
        policy_decision="BLOCK",
        metadata={"scope": scope, "reason": reason, "hint": hint},
    )
    return entry


@dataclass
class ComplianceDecision:
    allowed: bool
    decision: str  # ALLOW | OWNER_REVIEW | BLOCK
    reasons: list[str]
    policy_version: str
    regime: str


def evaluate_outreach_compliance(
    db: Session,
    *,
    workspace_id: str,
    company: Company,
    contact: Contact | None,
    channel: str,
    lia_assessment_id: str | None = None,
    physical_address: str = "",
) -> ComplianceDecision:
    reasons: list[str] = []

    # 1. Global suppression always vetoes
    suppressed, sup_reason = is_suppressed(
        db,
        workspace_id,
        email=contact.email_normalized if contact else None,
        domain=company.canonical_domain,
        phone=contact.phone_e164 if contact else company.phone_e164,
    )
    if suppressed or (contact and contact.is_suppressed):
        return ComplianceDecision(False, "BLOCK", [f"Global suppression active ({sup_reason or 'contact'})"], "global", "SUPPRESSION")

    # 2. Existing client / DNC protection
    if company.outreach_status in ("EXISTING_CLIENT", "DO_NOT_CONTACT"):
        return ComplianceDecision(False, "BLOCK", [f"Company outreach_status={company.outreach_status}"], "global", "ANTI_REPEAT")

    # 3. Cold WhatsApp / Instagram / LinkedIn automation strictly blocked
    if channel in ("WHATSAPP_CLOUD", "INSTAGRAM_API", "LINKEDIN_AUTO"):
        has_optin = False
        if contact:
            consent = db.execute(
                select(ConsentRecord).where(
                    ConsentRecord.contact_id == contact.id,
                    ConsentRecord.channel == channel,
                    ConsentRecord.lawful_basis == "EXPLICIT_CONSENT",
                    ConsentRecord.withdrawn_at.is_(None),
                )
            ).scalar_one_or_none()
            has_optin = consent is not None
        if not has_optin:
            return ComplianceDecision(
                False,
                "BLOCK",
                [f"Unsolicited automated outreach prohibited on {channel}. Use Assisted Queue or capture opt-in."],
                "platform-policy",
                "META_LINKEDIN_TOS",
            )

    policy = get_policy_for_country(company.country_code)
    version = str(policy.get("version", "2026.1"))
    regime = str(policy.get("regime", "CONSERVATIVE"))

    if channel == "EMAIL":
        if not contact or not contact.email_normalized:
            return ComplianceDecision(False, "BLOCK", ["Missing recipient email"], version, regime)
        if contact.email_verification_status == "INVALID":
            return ComplianceDecision(False, "BLOCK", ["Email failed verification (INVALID)"], version, regime)

        if policy.get("require_physical_address") and not (physical_address or "").strip():
            return ComplianceDecision(False, "BLOCK", ["Missing physical postal address required by policy"], version, regime)

        if policy.get("require_lia"):
            lia_ok = False
            if lia_assessment_id:
                lia = db.get(LIAssessment, lia_assessment_id)
                lia_ok = bool(lia and lia.is_active and lia.workspace_id == workspace_id)
            if not lia_ok:
                reasons.append(f"{regime} requires an active Legitimate Interest Assessment (LIA)")
                return ComplianceDecision(False, "OWNER_REVIEW", reasons, version, regime)

        # Check explicit opt-in override
        explicit_consent = db.execute(
            select(ConsentRecord).where(
                ConsentRecord.contact_id == contact.id,
                ConsentRecord.channel == "EMAIL",
                ConsentRecord.lawful_basis == "EXPLICIT_CONSENT",
                ConsentRecord.withdrawn_at.is_(None),
            )
        ).scalar_one_or_none()

        if explicit_consent:
            return ComplianceDecision(True, "ALLOW", ["Explicit opt-in consent on file"], version, regime)

        source_allowed = contact.email_source in policy.get("allowed_email_sources", [])
        entity_rule = (policy.get("entity_rules") or {}).get(company.entity_type, "OWNER_REVIEW_REQUIRED")

        if entity_rule == "REQUIRE_OPT_IN":
            return ComplianceDecision(False, "BLOCK", [f"{regime} requires explicit opt-in for {company.entity_type}"], version, regime)

        if not source_allowed:
            return ComplianceDecision(
                False,
                "OWNER_REVIEW",
                [f"Email source '{contact.email_source}' not auto-approved under {regime}"],
                version,
                regime,
            )

        if entity_rule in ("OWNER_REVIEW_REQUIRED", "REVIEW_UNLESS_CONSPICUOUS_OR_OPTIN"):
            if entity_rule == "REVIEW_UNLESS_CONSPICUOUS_OR_OPTIN" and contact.email_source == "CONSPICUOUSLY_PUBLISHED":
                return ComplianceDecision(True, "ALLOW", [f"Conspicuously published email allowed under {regime}"], version, regime)
            return ComplianceDecision(False, "OWNER_REVIEW", [f"{regime} requires owner review before sending"], version, regime)

        if policy.get("strict_owner_review"):
            return ComplianceDecision(False, "OWNER_REVIEW", [f"Strict regional policy ({regime}): owner approval required"], version, regime)

    return ComplianceDecision(True, "ALLOW", [f"Compliant under {regime} ({version})"], version, regime)


def erase_contact_dsr(db: Session, workspace_id: str, contact_id: str, actor_id: str) -> dict[str, Any]:
    """GDPR/PDPL erasure: removes PII while keeping salted SHA-256 suppression hash."""
    contact = db.get(Contact, contact_id)
    if not contact:
        raise ValueError("Contact not found")
    comp = db.get(Company, contact.company_id)
    if not comp or comp.workspace_id != workspace_id:
        raise ValueError("Contact not in workspace")

    if contact.email_normalized:
        add_suppression(db, workspace_id, scope="EMAIL_HASH", raw_value=contact.email_normalized, reason="GDPR_ERASURE", source="DSR")
    if contact.phone_e164:
        add_suppression(db, workspace_id, scope="PHONE_HASH", raw_value=contact.phone_e164, reason="GDPR_ERASURE", source="DSR")

    contact.full_name = "ERASED"
    contact.first_name = "ERASED"
    contact.role_title = None
    contact.email_normalized = None
    contact.phone_e164 = None
    contact.linkedin_url = None
    contact.instagram_handle = None
    contact.is_suppressed = True
    contact.is_erased = True

    record_audit(
        db,
        workspace_id=workspace_id,
        actor_type="USER",
        actor_id=actor_id,
        action="DSR_ERASURE_COMPLETED",
        resource_type="contact",
        resource_id=contact_id,
        policy_decision="ERASED_HASH_RETAINED",
        metadata={"note": "PII erased; salted SHA-256 suppression hash retained to prevent re-contact."},
    )
    return {"contact_id": contact_id, "erased": True, "suppression_hash_retained": True, "timestamp": datetime.now(timezone.utc).isoformat()}
