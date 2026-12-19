from __future__ import annotations

import httpx

from app.config import get_settings


def send_telegram_alert(title: str, body: str) -> tuple[bool, str]:
    """$0/mo unlimited instant mobile push alerts via official Telegram Bot API."""
    s = get_settings()
    if s.execution_mode == "MOCK" or not s.telegram_bot_token or not s.telegram_owner_chat_id:
        return False, "telegram_not_configured_or_mock"
    text = f"*{title}*\n\n{body}"
    url = f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage"
    try:
        with httpx.Client(timeout=8.0) as client:
            r = client.post(url, json={"chat_id": s.telegram_owner_chat_id, "text": text, "parse_mode": "Markdown"})
            if r.status_code == 200:
                return True, "sent"
            return False, f"telegram_http_{r.status_code}"
    except Exception as exc:
        return False, str(exc)
