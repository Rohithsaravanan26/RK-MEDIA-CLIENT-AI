from __future__ import annotations

import httpx

from app.config import get_settings


def send_meta_reactive_reply(recipient_id: str, message_text: str) -> tuple[bool, str]:
    """Official Meta Graph API reactive reply (ONLY allowed inside 24h window after user initiates!).
    Never implements unsolicited cold outbound Instagram or Facebook DMs.
    """
    s = get_settings()
    if s.execution_mode == "MOCK" or not s.meta_page_access_token:
        return False, "meta_mock_or_unconfigured"
    try:
        with httpx.Client(timeout=10.0) as client:
            r = client.post(
                "https://graph.facebook.com/v21.0/me/messages",
                params={"access_token": s.meta_page_access_token},
                json={"recipient": {"id": recipient_id}, "message": {"text": message_text}},
            )
            if r.status_code == 200:
                return True, r.json().get("message_id", "ok")
            return False, f"meta_http_{r.status_code}: {r.text[:160]}"
    except Exception as exc:
        return False, str(exc)
