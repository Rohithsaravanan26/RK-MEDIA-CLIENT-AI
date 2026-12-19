from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.security import is_safe_public_url

EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
IG_RE = re.compile(r"(?:https?://(?:www\.)?instagram\.com/)([a-zA-Z0-9_.]+)", re.I)
LI_RE = re.compile(r"(https?://(?:www\.)?linkedin\.com/(?:company|in)/[a-zA-Z0-9_-]+)", re.I)
YT_RE = re.compile(r"(https?://(?:www\.)?youtube\.com/(?:@|channel/|c/)[a-zA-Z0-9_.-]+)", re.I)

BLOCKED_EMAIL_PREFIXES = ("noreply@", "no-reply@", "donotreply@", "sentry@", "example@", "wixpress@")
DISPOSABLE_DOMAINS = {"mailinator.com", "guerrillamail.com", "tempmail.com", "10minutemail.com", "yopmail.com", "example.com"}
ROLE_PREFIXES = ("info@", "hello@", "contact@", "booking@", "bookings@", "events@", "studio@", "sales@", "office@", "team@", "hi@")


def classify_email_syntax_and_mx(email: str, check_dns: bool = False) -> str:
    """$0 email validator: syntax + disposable domain + optional free DNS MX lookup (no aggressive SMTP probing)."""
    norm = (email or "").strip().lower()
    if not EMAIL_RE.fullmatch(norm):
        return "INVALID"
    if any(norm.startswith(p) for p in BLOCKED_EMAIL_PREFIXES):
        return "INVALID"
    domain = norm.split("@", 1)[1]
    if domain in DISPOSABLE_DOMAINS:
        return "INVALID"
    if check_dns:
        try:
            import dns.resolver

            answers = dns.resolver.resolve(domain, "MX", lifetime=3.0)
            if len(answers) == 0:
                return "INVALID"
            return "MX_OK"
        except Exception:
            return "INVALID"
    return "VALID"


def _robots_allowed(url: str, user_agent: str = "RKMediaWorksEngine") -> bool:
    try:
        parsed = urlparse(url)
        robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
        ok, _ = is_safe_public_url(robots_url, resolve_dns=True)
        if not ok:
            return False
        rp = RobotFileParser()
        with httpx.Client(timeout=3.0, follow_redirects=False) as client:
            r = client.get(robots_url, headers={"User-Agent": user_agent})
            if r.status_code != 200:
                return True
            rp.parse(r.text.splitlines())
            return rp.can_fetch(user_agent, url)
    except Exception:
        return True


def fetch_public_website_safely(url: str, max_bytes: int = 400_000, user_agent: str = "RKMediaWorksEngine/1.0") -> tuple[str, str]:
    """SSRF-guarded, robots.txt-compliant public website text extractor."""
    ok, reason = is_safe_public_url(url, resolve_dns=True)
    if not ok:
        raise ValueError(f"SSRF guard blocked URL: {reason}")
    if not _robots_allowed(url, user_agent=user_agent):
        raise ValueError("Blocked by robots.txt")

    current = url
    with httpx.Client(timeout=5.0, follow_redirects=False) as client:
        for _ in range(3):
            ok, reason = is_safe_public_url(current, resolve_dns=True)
            if not ok:
                raise ValueError(f"Redirect blocked by SSRF guard: {reason}")
            resp = client.get(current, headers={"User-Agent": user_agent})
            if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
                current = urljoin(current, resp.headers["location"])
                continue
            resp.raise_for_status()
            return current, resp.text[:max_bytes]
    raise ValueError("Too many redirects")


def extract_public_contacts_from_html(html_text: str) -> dict:
    emails = sorted(
        {
            e.lower()
            for e in EMAIL_RE.findall(html_text or "")
            if not any(e.lower().startswith(p) for p in BLOCKED_EMAIL_PREFIXES)
            and e.lower().split("@", 1)[1] not in DISPOSABLE_DOMAINS
            and not e.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif"))
        }
    )
    # Prefer direct non-generic work emails slightly over generic role inboxes
    emails.sort(key=lambda e: 1 if any(e.startswith(p) for p in ROLE_PREFIXES) else 0)
    ig_matches = [m for m in IG_RE.findall(html_text or "") if m.lower() not in ("p", "reel", "reels", "explore", "accounts")]
    li_matches = LI_RE.findall(html_text or "")
    yt_matches = YT_RE.findall(html_text or "")

    clean_text = re.sub(r"<script[^>]*>.*?</script>", " ", html_text or "", flags=re.S | re.I)
    clean_text = re.sub(r"<style[^>]*>.*?</style>", " ", clean_text, flags=re.S | re.I)
    clean_text = re.sub(r"<[^>]+>", " ", clean_text)
    clean_text = re.sub(r"\s+", " ", clean_text).strip()

    has_editor_hiring = bool(re.search(r"\b(video editor|post[- ]production|reel editor|hiring.*editor)\b", clean_text, re.I))
    wa_matches = re.findall(r"wa\.me/([0-9]{8,15})", html_text or "", re.I)
    return {
        "emails": emails[:5],
        "instagram_handle": ig_matches[0].lower() if ig_matches else None,
        "linkedin_url": li_matches[0] if li_matches else None,
        "youtube_url": yt_matches[0] if yt_matches else None,
        "whatsapp_phone": f"+{wa_matches[0]}" if wa_matches else None,
        "has_editor_hiring": has_editor_hiring,
        "text_excerpt": clean_text[:3500],
    }


def enrich_website_multi_page(base_url: str) -> dict:
    """Safely inspects homepage, /contact, and /about to maximize real email, IG & WhatsApp discovery."""
    combined: dict = {
        "emails": [],
        "instagram_handle": None,
        "linkedin_url": None,
        "youtube_url": None,
        "whatsapp_phone": None,
        "has_editor_hiring": False,
        "text_excerpt": "",
    }
    seen_emails: set[str] = set()
    parsed = urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    for candidate in (base_url, f"{origin}/contact", f"{origin}/about"):
        try:
            _u, html_txt = fetch_public_website_safely(candidate)
            info = extract_public_contacts_from_html(html_txt)
            for e in info.get("emails") or []:
                if e not in seen_emails:
                    seen_emails.add(e)
                    combined["emails"].append(e)
            for k in ("instagram_handle", "linkedin_url", "youtube_url", "whatsapp_phone"):
                if not combined[k] and info.get(k):
                    combined[k] = info[k]
            combined["has_editor_hiring"] = combined["has_editor_hiring"] or bool(info.get("has_editor_hiring"))
            if not combined["text_excerpt"]:
                combined["text_excerpt"] = info.get("text_excerpt", "")
            # Stop early once we have email + IG (saves bandwidth & keeps discovery fast!)
            if combined["emails"] and combined["instagram_handle"]:
                break
        except Exception:
            continue
    return combined
