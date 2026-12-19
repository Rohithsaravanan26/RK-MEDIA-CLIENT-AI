from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.integrations.telegram import send_telegram_alert
from app.models import Notification


def emit_notification(
    db: Session,
    *,
    workspace_id: str,
    severity: str,  # INFO | OPPORTUNITY | WARNING | CRITICAL
    category: str,
    title: str,
    body: str,
    entity_ref: dict[str, Any] | None = None,
    push_telegram: bool = False,
) -> Notification:
    channels = ["IN_APP"]
    if push_telegram or severity in ("OPPORTUNITY", "CRITICAL"):
        ok, _ = send_telegram_alert(f"[RK Engine · {category}] {title}", body)
        if ok:
            channels.append("TELEGRAM")

    n = Notification(
        workspace_id=workspace_id,
        severity=severity,
        category=category,
        title=title[:220],
        body=body,
        entity_ref_json=entity_ref or {},
        dispatched_channels_json=channels,
    )
    db.add(n)
    db.flush()
    return n
