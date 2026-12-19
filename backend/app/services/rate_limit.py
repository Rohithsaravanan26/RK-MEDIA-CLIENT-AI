from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.models import ConnectedAccount, RateLimitEvent

# Safe progressive warm-up curve for free Gmail / fresh Workspace mailboxes
WARMUP_SCHEDULE = [
    (3, 5),
    (7, 10),
    (14, 15),
    (21, 22),
    (9999, 30),
]


def effective_daily_limit(account: ConnectedAccount) -> int:
    warmup_cap = 30
    for max_day, cap in WARMUP_SCHEDULE:
        if account.warmup_day <= max_day:
            warmup_cap = cap
            break
    return min(account.daily_quota_limit, warmup_cap)


@dataclass
class QuotaResult:
    allowed: bool
    reason: str
    used_today: int
    limit_today: int
    used_hour: int
    limit_hour: int


def check_account_quota(db: Session, account: ConnectedAccount) -> QuotaResult:
    now = datetime.now(timezone.utc)
    if account.status in ("PAUSED", "ERROR", "REVOKED"):
        return QuotaResult(False, f"Account status is {account.status}", 0, 0, 0, 0)
    if account.circuit_open_until:
        until = account.circuit_open_until if account.circuit_open_until.tzinfo else account.circuit_open_until.replace(tzinfo=timezone.utc)
        if until > now:
            return QuotaResult(False, f"Circuit breaker open until {until.isoformat()}", 0, 0, 0, 0)

    # Deliverability kill-switch
    if account.bounce_rate_7d > 0.02:
        return QuotaResult(False, f"Deliverability guard: bounce rate {account.bounce_rate_7d:.1%} > 2.0%", 0, 0, 0, 0)
    if account.complaint_rate_7d > 0.001:
        return QuotaResult(False, f"Deliverability guard: complaint rate {account.complaint_rate_7d:.2%} > 0.1%", 0, 0, 0, 0)

    day_start = now - timedelta(hours=24)
    hour_start = now - timedelta(hours=1)
    used_today = int(
        db.execute(
            select(func.coalesce(func.sum(RateLimitEvent.units), 0)).where(
                RateLimitEvent.account_id == account.id,
                RateLimitEvent.recorded_at >= day_start,
            )
        ).scalar_one()
    )
    used_hour = int(
        db.execute(
            select(func.coalesce(func.sum(RateLimitEvent.units), 0)).where(
                RateLimitEvent.account_id == account.id,
                RateLimitEvent.recorded_at >= hour_start,
            )
        ).scalar_one()
    )
    limit_today = effective_daily_limit(account)
    limit_hour = account.hourly_quota_limit

    if used_today >= limit_today:
        return QuotaResult(False, f"Daily rolling quota reached ({used_today}/{limit_today})", used_today, limit_today, used_hour, limit_hour)
    if used_hour >= limit_hour:
        return QuotaResult(False, f"Hourly rolling quota reached ({used_hour}/{limit_hour})", used_today, limit_today, used_hour, limit_hour)

    return QuotaResult(True, "ok", used_today, limit_today, used_hour, limit_hour)


def consume_quota(db: Session, workspace_id: str, account_id: str, action: str = "SEND", units: int = 1) -> None:
    db.add(RateLimitEvent(workspace_id=workspace_id, account_id=account_id, action=action, units=units))
    db.flush()


def record_account_failure(db: Session, account: ConnectedAccount, error_msg: str, threshold: int = 3, cooldown_minutes: int = 30) -> bool:
    """Trips circuit breaker after consecutive failures. Returns True if opened."""
    account.consecutive_errors += 1
    if account.consecutive_errors >= threshold:
        account.status = "COOLDOWN"
        account.circuit_open_until = datetime.now(timezone.utc) + timedelta(minutes=cooldown_minutes)
        record_audit(
            db,
            workspace_id=account.workspace_id,
            action="CIRCUIT_BREAKER_OPENED",
            resource_type="connected_account",
            resource_id=account.id,
            policy_decision="COOLDOWN",
            metadata={"errors": account.consecutive_errors, "last_error": error_msg[:200]},
        )
        db.flush()
        return True
    db.flush()
    return False


def record_account_success(db: Session, account: ConnectedAccount) -> None:
    account.consecutive_errors = 0
    if account.status == "COOLDOWN":
        account.status = "ACTIVE"
        account.circuit_open_until = None
    db.flush()
