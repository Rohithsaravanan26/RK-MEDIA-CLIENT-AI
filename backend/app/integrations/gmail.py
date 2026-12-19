from __future__ import annotations

import base64
import json
from email.message import EmailMessage
from typing import Any

import httpx

from app.config import get_settings
from app.integrations.base import EmailSendResult


def build_rfc8058_mime_message(
    *,
    from_addr: str,
    to_addr: str,
    subject: str,
    body_text: str,
    unsubscribe_url: str,
) -> str:
    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg["List-Unsubscribe"] = f"<{unsubscribe_url}>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(body_text)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def refresh_gmail_access_token(creds: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """Refreshes an expired Google OAuth access token using refresh_token (production reliability)."""
    s = get_settings()
    rt = creds.get("refresh_token")
    if not rt or not s.google_oauth_client_id or not s.google_oauth_client_secret:
        return creds.get("access_token"), creds
    try:
        with httpx.Client(timeout=12.0) as client:
            r = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": s.google_oauth_client_id,
                    "client_secret": s.google_oauth_client_secret,
                    "refresh_token": rt,
                    "grant_type": "refresh_token",
                },
            )
            if r.status_code == 200:
                refreshed = r.json()
                updated = {**creds, **refreshed, "refresh_token": rt}
                return updated.get("access_token"), updated
    except Exception:
        pass
    return creds.get("access_token"), creds


def send_via_gmail_api(
    *,
    access_token: str,
    from_addr: str,
    to_addr: str,
    subject: str,
    body_text: str,
    unsubscribe_url: str,
) -> EmailSendResult:
    raw = build_rfc8058_mime_message(
        from_addr=from_addr,
        to_addr=to_addr,
        subject=subject,
        body_text=body_text,
        unsubscribe_url=unsubscribe_url,
    )
    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.post(
                "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                headers={"Authorization": f"Bearer {access_token}"},
                json={"raw": raw},
            )
            if r.status_code >= 400:
                return EmailSendResult(ok=False, error=f"Gmail API {r.status_code}: {r.text[:200]}")
            data = r.json()
            return EmailSendResult(ok=True, external_message_id=data.get("id"), thread_id=data.get("threadId"))
    except Exception as exc:
        return EmailSendResult(ok=False, error=str(exc))


def _decode_body_part(payload: dict[str, Any]) -> str:
    body = payload.get("body") or {}
    data = body.get("data")
    if data:
        try:
            padded = data + "=" * (-len(data) % 4)
            return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
        except Exception:
            pass
    for part in payload.get("parts") or []:
        if part.get("mimeType") == "text/plain":
            txt = _decode_body_part(part)
            if txt:
                return txt
    return ""


def fetch_recent_gmail_inbox_messages(access_token: str, max_results: int = 15) -> list[dict[str, str]]:
    """Fetches recent inbound inbox messages via official Gmail API (gmail.readonly)."""
    results: list[dict[str, str]] = []
    with httpx.Client(timeout=15.0) as client:
        lr = client.get(
            "https://gmail.googleapis.com/gmail/v1/users/me/messages",
            headers={"Authorization": f"Bearer {access_token}"},
            params={"q": "in:inbox newer_than:7d", "maxResults": max_results},
        )
        if lr.status_code != 200:
            return results
        for ref in lr.json().get("messages") or []:
            mid = ref.get("id")
            if not mid:
                continue
            mr = client.get(
                f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}",
                headers={"Authorization": f"Bearer {access_token}"},
                params={"format": "full"},
            )
            if mr.status_code != 200:
                continue
            data = mr.json()
            payload = data.get("payload") or {}
            headers = {h["name"].lower(): h["value"] for h in payload.get("headers") or []}
            results.append({
                "id": mid,
                "thread_id": data.get("threadId", ""),
                "from": headers.get("from", ""),
                "subject": headers.get("subject", ""),
                "body": (_decode_body_part(payload) or data.get("snippet", ""))[:3000],
            })
    return results


def ensure_fresh_gmail_token(account) -> tuple[str, bool]:
    """Decrypts vault credentials, refreshes via refresh_token, returns (access_token, changed)."""
    from app.security import decrypt_secret, encrypt_secret

    if not account.encrypted_credentials:
        return "", False
    creds = json.loads(decrypt_secret(account.encrypted_credentials))
    old_tok = creds.get("access_token", "")
    new_tok, updated = refresh_gmail_access_token(creds)
    if new_tok and new_tok != old_tok:
        account.encrypted_credentials = encrypt_secret(json.dumps(updated))
        return new_tok, True
    return new_tok or "", False
