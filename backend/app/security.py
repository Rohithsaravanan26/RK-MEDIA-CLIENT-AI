from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import os
import secrets
import socket
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import jwt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db

bearer_scheme = HTTPBearer(auto_error=False)


# --- Password Hashing (stdlib scrypt — zero native wheel failures on Python 3.13) ---
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_b64, dk_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


# --- AES-256-GCM Credential Vault ---
def _aes_key() -> bytes:
    raw = get_settings().token_encryption_key.encode("utf-8")
    return hashlib.sha256(raw).digest()  # Always 32 bytes


def encrypt_secret(plaintext: str) -> str:
    nonce = os.urandom(12)
    aes = AESGCM(_aes_key())
    ct = aes.encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode("ascii")


def decrypt_secret(ciphertext_b64: str) -> str:
    blob = base64.b64decode(ciphertext_b64)
    nonce, ct = blob[:12], blob[12:]
    aes = AESGCM(_aes_key())
    return aes.decrypt(nonce, ct, None).decode("utf-8")


# --- Salted SHA-256 Hashing for Suppression / Erasure ---
def salted_hash(value: str) -> str:
    salt = get_settings().suppression_salt
    norm = value.strip().lower()
    return hashlib.sha256(f"{salt}:{norm}".encode("utf-8")).hexdigest()


def mask_email(email: str) -> str:
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    head = local[0] if local else "*"
    return f"{head}***@{domain}"


# --- Signed Unsubscribe & Internal Tick HMAC ---
def create_unsubscribe_token(workspace_id: str, email_hash: str) -> str:
    payload = {
        "sub": "unsubscribe",
        "wid": workspace_id,
        "eh": email_hash,
        "iat": int(time.time()),
    }
    return jwt.encode(payload, get_settings().secret_key, algorithm="HS256")


def verify_unsubscribe_token(token: str) -> tuple[str, str]:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
        if data.get("sub") != "unsubscribe":
            raise ValueError("Invalid token purpose")
        return str(data["wid"]), str(data["eh"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid unsubscribe token") from exc


def verify_hmac_signature(body: bytes, signature_header: str | None, secret: str) -> bool:
    if not secret or not signature_header:
        return False
    sig = signature_header.replace("sha256=", "").strip()
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


# --- JWT Auth ---
def create_token(user_id: str, workspace_id: str, role: str, token_type: str = "access") -> str:
    s = get_settings()
    delta = timedelta(minutes=s.access_token_minutes) if token_type == "access" else timedelta(days=s.refresh_token_days)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "wid": workspace_id,
        "role": role,
        "typ": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + delta).timestamp()),
    }
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def decode_token(token: str, expected_type: str = "access") -> dict:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
        if data.get("typ") != expected_type:
            raise HTTPException(status_code=401, detail="Invalid token type")
        return data
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status_code=401, detail="Token expired") from exc
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid token") from exc


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    from app.models import User

    if creds is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    data = decode_token(creds.credentials, expected_type="access")
    user = db.get(User, data["sub"])
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not active")
    return user


def require_roles(*allowed_roles: str):
    def _dep(user=Depends(get_current_user)):
        if user.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"Requires role in {allowed_roles}")
        return user

    return _dep


# --- SSRF-Safe URL Guard ---
def is_safe_public_url(url: str, resolve_dns: bool = False) -> tuple[bool, str]:
    try:
        parsed = urlparse(url)
    except Exception:
        return False, "Malformed URL"
    if parsed.scheme not in ("http", "https"):
        return False, "Only http/https schemes allowed"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "Missing hostname"
    blocked_hosts = {"localhost", "metadata.google.internal", "metadata", "169.254.169.254"}
    if host in blocked_hosts or host.endswith(".local") or host.endswith(".internal"):
        return False, f"Blocked host: {host}"

    def _check_ip(raw_ip: str) -> tuple[bool, str]:
        ip = ipaddress.ip_address(raw_ip)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return False, f"Blocked non-public IP: {raw_ip}"
        return True, "ok"

    try:
        return _check_ip(host)
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                ok, reason = _check_ip(info[4][0])
                if not ok:
                    return False, reason
        except Exception as exc:
            return False, f"DNS resolution failed: {exc}"
    return True, "ok"
