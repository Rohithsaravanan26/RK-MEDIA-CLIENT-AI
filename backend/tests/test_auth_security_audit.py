from __future__ import annotations

from app.audit import record_audit, verify_audit_chain
from app.models import AuditLog
from app.security import decrypt_secret, encrypt_secret, hash_password, is_safe_public_url, verify_password


def test_password_scrypt_roundtrip():
    h = hash_password("StrongPass!2026")
    assert verify_password("StrongPass!2026", h)
    assert not verify_password("wrong", h)


def test_aes_gcm_credential_vault():
    secret = '{"access_token":"ya29.mock-secret"}'
    ct = encrypt_secret(secret)
    assert ct != secret
    assert "mock-secret" not in ct
    assert decrypt_secret(ct) == secret


def test_ssrf_guard_blocks_internal_targets():
    for bad in [
        "http://localhost:8000/secret",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/internal",
        "http://192.168.1.1",
        "file:///etc/passwd",
    ]:
        ok, _ = is_safe_public_url(bad, resolve_dns=False)
        assert not ok, f"Should have blocked {bad}"
    ok, _ = is_safe_public_url("https://rk-media-works.vercel.app/global", resolve_dns=False)
    assert ok


def test_audit_hash_chain_detects_tamper(test_db):
    db, ws = test_db
    record_audit(db, workspace_id=ws.id, action="TEST_EVENT_1")
    record_audit(db, workspace_id=ws.id, action="TEST_EVENT_2")
    db.commit()
    ok, count, err = verify_audit_chain(db, ws.id)
    assert ok and count >= 2 and err is None

    # Tamper with an audit entry directly
    first = db.query(AuditLog).filter(AuditLog.workspace_id == ws.id, AuditLog.seq == 1).first()
    first.action = "TAMPERED_ACTION"
    db.commit()
    ok2, _, err2 = verify_audit_chain(db, ws.id)
    assert not ok2 and "tamper" in (err2 or "").lower()
