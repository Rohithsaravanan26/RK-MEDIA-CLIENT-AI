from __future__ import annotations

from app.models import ConnectedAccount
from app.services.rate_limit import (
    check_account_quota,
    consume_quota,
    effective_daily_limit,
    record_account_failure,
    record_account_success,
)


def test_warmup_quota_and_circuit_breaker(test_db):
    db, ws = test_db
    acct = ConnectedAccount(
        workspace_id=ws.id,
        provider="gmail",
        account_identifier="test@rk.example",
        status="WARMING",
        daily_quota_limit=30,
        hourly_quota_limit=10,
        warmup_day=2,  # warm-up cap = 5/day
    )
    db.add(acct)
    db.flush()

    assert effective_daily_limit(acct) == 5
    for _ in range(5):
        assert check_account_quota(db, acct).allowed
        consume_quota(db, ws.id, acct.id)
    assert not check_account_quota(db, acct).allowed

    # Test deliverability kill-switch
    acct.bounce_rate_7d = 0.05
    assert "bounce rate" in check_account_quota(db, acct).reason.lower()
    acct.bounce_rate_7d = 0.0

    # Test circuit breaker after 3 errors
    assert not record_account_failure(db, acct, "err1", threshold=3)
    assert not record_account_failure(db, acct, "err2", threshold=3)
    assert record_account_failure(db, acct, "err3", threshold=3)
    assert acct.status == "COOLDOWN"
    record_account_success(db, acct)
    assert acct.status == "ACTIVE"
