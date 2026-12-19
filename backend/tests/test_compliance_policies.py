from __future__ import annotations

from app.models import Company, Contact, LIAssessment
from app.security import salted_hash
from app.services.compliance import (
    add_suppression,
    erase_contact_dsr,
    evaluate_outreach_compliance,
    is_suppressed,
)


def _mk_company_contact(db, ws_id: str, country: str, entity_type: str = "CORPORATE", source: str = "CONSPICUOUSLY_PUBLISHED", email: str = "hello@testagency.example"):
    c = Company(workspace_id=ws_id, legal_name="Test Agency", display_name="Test Agency", canonical_domain="testagency.example", country_code=country, entity_type=entity_type)
    db.add(c)
    db.flush()
    ct = Contact(company_id=c.id, full_name="Jane", first_name="Jane", email_normalized=email, email_hash=salted_hash(email), email_source=source, email_verification_status="VALID")
    db.add(ct)
    db.flush()
    return c, ct


def test_us_allows_corporate_with_address(test_db):
    db, ws = test_db
    c, ct = _mk_company_contact(db, ws.id, "US")
    dec = evaluate_outreach_compliance(db, workspace_id=ws.id, company=c, contact=ct, channel="EMAIL", physical_address="123 Main St, USA")
    assert dec.allowed and dec.decision == "ALLOW" and dec.regime == "CAN-SPAM"


def test_eu_and_ae_require_owner_review(test_db):
    db, ws = test_db
    lia = LIAssessment(workspace_id=ws.id, title="EU LIA", country_codes_json=["EU"], purpose="p", necessity_analysis="n", balancing_test="b", safeguards="s")
    db.add(lia)
    db.flush()

    c_de, ct_de = _mk_company_contact(db, ws.id, "DE", email="info@de-agency.example")
    dec_de = evaluate_outreach_compliance(db, workspace_id=ws.id, company=c_de, contact=ct_de, channel="EMAIL", lia_assessment_id=lia.id, physical_address="Addr")
    assert not dec_de.allowed and dec_de.decision == "OWNER_REVIEW"

    c_ae, ct_ae = _mk_company_contact(db, ws.id, "AE", email="info@ae-agency.example")
    dec_ae = evaluate_outreach_compliance(db, workspace_id=ws.id, company=c_ae, contact=ct_ae, channel="EMAIL", lia_assessment_id=lia.id, physical_address="Addr")
    assert not dec_ae.allowed and dec_ae.decision == "OWNER_REVIEW"


def test_uk_sole_trader_blocked_without_opt_in(test_db):
    db, ws = test_db
    lia = LIAssessment(workspace_id=ws.id, title="UK LIA", country_codes_json=["UK"], purpose="p", necessity_analysis="n", balancing_test="b", safeguards="s")
    db.add(lia)
    db.flush()
    c, ct = _mk_company_contact(db, ws.id, "UK", entity_type="SOLE_TRADER", email="solo@uk-video.example")
    dec = evaluate_outreach_compliance(db, workspace_id=ws.id, company=c, contact=ct, channel="EMAIL", lia_assessment_id=lia.id, physical_address="Addr")
    assert not dec.allowed and dec.decision == "BLOCK"


def test_cold_whatsapp_and_instagram_blocked_by_policy(test_db):
    db, ws = test_db
    c, ct = _mk_company_contact(db, ws.id, "US", email="wa@test.example")
    assert evaluate_outreach_compliance(db, workspace_id=ws.id, company=c, contact=ct, channel="WHATSAPP_CLOUD").decision == "BLOCK"
    assert evaluate_outreach_compliance(db, workspace_id=ws.id, company=c, contact=ct, channel="INSTAGRAM_API").decision == "BLOCK"


def test_gdpr_erasure_removes_pii_but_keeps_suppression_hash(test_db):
    db, ws = test_db
    email = "erase.me@eu-events.example"
    c, ct = _mk_company_contact(db, ws.id, "FR", email=email)
    res = erase_contact_dsr(db, ws.id, ct.id, "owner")
    assert res["erased"] is True and res["suppression_hash_retained"] is True
    assert ct.email_normalized is None and ct.full_name == "ERASED"
    sup, reason = is_suppressed(db, ws.id, email=email)
    assert sup and "GDPR_ERASURE" in (reason or "")


def test_global_suppression_overrides_allow(test_db):
    db, ws = test_db
    email = "stop@us-events.example"
    c, ct = _mk_company_contact(db, ws.id, "US", email=email)
    add_suppression(db, ws.id, scope="EMAIL_HASH", raw_value=email, reason="UNSUBSCRIBE")
    dec = evaluate_outreach_compliance(db, workspace_id=ws.id, company=c, contact=ct, channel="EMAIL", physical_address="Addr")
    assert not dec.allowed and dec.decision == "BLOCK"
