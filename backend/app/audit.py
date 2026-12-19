from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models import AuditLog


def _compute_hash(prev_hash: str, seq: int, action: str, actor_id: str, resource_type: str, resource_id: str, decision: str, metadata: dict[str, Any]) -> str:
    payload = json.dumps(
        {
            "prev_hash": prev_hash,
            "seq": seq,
            "action": action,
            "actor_id": actor_id,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "policy_decision": decision,
            "metadata": metadata,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def record_audit(
    db: Session,
    *,
    workspace_id: str,
    action: str,
    actor_type: str = "SYSTEM",
    actor_id: str = "system",
    resource_type: str = "",
    resource_id: str = "",
    policy_decision: str = "ALLOW",
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    meta = metadata or {}
    last = db.execute(
        select(AuditLog).where(AuditLog.workspace_id == workspace_id).order_by(desc(AuditLog.seq)).limit(1)
    ).scalar_one_or_none()
    seq = (last.seq + 1) if last else 1
    prev_hash = last.entry_hash if last else "0" * 64
    entry_hash = _compute_hash(prev_hash, seq, action, actor_id, resource_type, resource_id, policy_decision, meta)
    row = AuditLog(
        workspace_id=workspace_id,
        seq=seq,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        policy_decision=policy_decision,
        metadata_json=meta,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
    )
    db.add(row)
    db.flush()
    return row


def verify_audit_chain(db: Session, workspace_id: str) -> tuple[bool, int, str | None]:
    rows = db.execute(
        select(AuditLog).where(AuditLog.workspace_id == workspace_id).order_by(AuditLog.seq.asc())
    ).scalars().all()
    prev = "0" * 64
    for row in rows:
        if row.prev_hash != prev:
            return False, row.seq, f"prev_hash mismatch at seq {row.seq}"
        expected = _compute_hash(
            row.prev_hash,
            row.seq,
            row.action,
            row.actor_id,
            row.resource_type,
            row.resource_id,
            row.policy_decision,
            row.metadata_json or {},
        )
        if row.entry_hash != expected:
            return False, row.seq, f"entry_hash tamper detected at seq {row.seq}"
        prev = row.entry_hash
    return True, len(rows), None
