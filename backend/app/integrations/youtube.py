from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.config import get_settings
from app.integrations.base import DiscoveredBusiness

YT_API = "https://www.googleapis.com/youtube/v3"
_ISO_DUR_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")
_URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
_SKIP_DOMAINS = ("youtube.com", "youtu.be", "instagram.com", "facebook.com", "twitter.com", "x.com", "tiktok.com", "linkedin.com", "linktr.ee", "bit.ly")

COUNTRY_NAMES = {
    "US": "USA",
    "UK": "UK",
    "CA": "Canada",
    "AU": "Australia",
    "AE": "Dubai UAE",
    "DE": "Germany",
    "EU": "Europe",
}
COUNTRY_TZ = {
    "US": "America/New_York",
    "UK": "Europe/London",
    "CA": "America/Toronto",
    "AU": "Australia/Sydney",
    "AE": "Asia/Dubai",
    "DE": "Europe/Berlin",
    "EU": "Europe/Berlin",
}


ROTATION_SLOTS: list[tuple[str, str, str]] = [
    ("US", "Austin", "Event Production"),
    ("US", "Miami", "Wedding Production"),
    ("US", "Chicago", "Corporate Event Agency"),
    ("US", "Los Angeles", "Experiential Marketing"),
    ("US", "New York", "AV & Live Events"),
    ("US", "Washington DC", "Event Design Studio"),
    ("UK", "London", "Event Production"),
    ("UK", "Manchester", "Wedding Production"),
    ("CA", "Toronto", "Event Production"),
    ("CA", "Vancouver", "Event Videography"),
    ("AU", "Sydney", "Event Production"),
    ("AU", "Melbourne", "Wedding Production"),
    ("AE", "Dubai", "Event Production"),
    ("AE", "Dubai", "Wedding Production"),
    ("AE", "Abu Dhabi", "Corporate Event Agency"),
    ("US", "Dallas", "Event Videography"),
    ("US", "Atlanta", "Event Production"),
    ("US", "Las Vegas", "AV & Live Events"),
    ("UK", "Birmingham", "Corporate Event Agency"),
    ("DE", "Berlin", "Event Design Studio"),
    ("NL", "Amsterdam", "Event Production"),
    ("FR", "Paris", "Wedding Production"),
    ("US", "San Diego", "Wedding Production"),
    ("US", "Boston", "Corporate Event Agency"),
]


def pick_rotation_slot(seed_index: int) -> tuple[str, str, str]:
    """Rotates cleanly across target cities & verticals so every Autopilot click discovers fresh real companies."""
    return ROTATION_SLOTS[seed_index % len(ROTATION_SLOTS)]


def discover_event_companies_via_youtube(
    countries: list[str],
    cities: list[str],
    industries: list[str],
    max_results: int = 10,
    query_override: str | None = None,
) -> list[DiscoveredBusiness]:
    """Discovers REAL video-producing event companies via official YouTube Data API v3 ($0 free quota, no billing card)."""
    api_key = get_settings().youtube_api_key
    if not api_key:
        raise ValueError("YOUTUBE_API_KEY is not set in environment.")

    country_code = (countries[0] if countries else "US").upper()
    if country_code == "GB":
        country_code = "UK"
    ind = industries[0] if industries else "Event Production"
    loc = cities[0] if cities else COUNTRY_NAMES.get(country_code, country_code)
    query = query_override or f"{ind} {loc}"

    results: list[DiscoveredBusiness] = []
    with httpx.Client(timeout=15.0) as client:
        sr = client.get(
            f"{YT_API}/search",
            params={
                "part": "snippet",
                "type": "channel",
                "q": query,
                "maxResults": min(max(max_results, 1), 25),
                "key": api_key,
            },
        )
        sr.raise_for_status()
        items = sr.json().get("items") or []
        chan_ids = [it["id"]["channelId"] for it in items if it.get("id", {}).get("channelId")]
        if not chan_ids:
            return results

        # Batch 1-unit channels.list for full descriptions, stats & custom URLs
        cr = client.get(
            f"{YT_API}/channels",
            params={
                "part": "snippet,statistics",
                "id": ",".join(chan_ids),
                "key": api_key,
            },
        )
        cr.raise_for_status()
        for ch in cr.json().get("items") or []:
            sn = ch.get("snippet") or {}
            st = ch.get("statistics") or {}
            title = (sn.get("title") or "").strip()
            if not title:
                continue
            desc = sn.get("description") or ""
            handle = sn.get("customUrl") or ""
            yt_url = f"https://www.youtube.com/{handle}" if handle.startswith("@") else f"https://www.youtube.com/channel/{ch['id']}"

            # Extract first non-social public website & public business email from channel bio
            website = None
            for u in _URL_RE.findall(desc):
                ul = u.lower()
                if not any(sd in ul for sd in _SKIP_DOMAINS):
                    website = u.rstrip(".,;")
                    break
            emails = [e.lower() for e in _EMAIL_RE.findall(desc) if "example" not in e.lower()]
            ig_match = re.search(r"instagram\.com/([a-zA-Z0-9_.]+)", desc, re.I)

            results.append(
                DiscoveredBusiness(
                    name=title,
                    industry=ind,
                    country_code=sn.get("country") or country_code,
                    city=cities[0] if cities else None,
                    website_url=website,
                    email=emails[0] if emails else None,
                    instagram_handle=ig_match.group(1).lower() if ig_match else None,
                    external_place_id=f"yt:{ch['id']}",
                    timezone=COUNTRY_TZ.get(country_code, "UTC"),
                    source="youtube_data_api_v3",
                    raw_metadata={
                        "youtube_channel_url": yt_url,
                        "youtube_channel_id": ch["id"],
                        "youtube_subscribers": int(st.get("subscriberCount", 0)),
                        "total_videos": int(st.get("videoCount", 0)),
                        "bio_excerpt": desc[:300],
                    },
                )
            )
    return results


def _parse_duration_seconds(iso: str) -> int:
    m = _ISO_DUR_RE.match(iso or "")
    if not m:
        return 0
    h, mn, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mn * 60 + s


def audit_youtube_channel_low_quota(channel_url_or_handle: str) -> dict[str, Any]:
    """Audits a YouTube channel using ONLY 1-unit endpoints (channels/playlistItems/videos = 3 units total)."""
    api_key = get_settings().youtube_api_key
    if not api_key:
        return {"ok": False, "error": "YOUTUBE_API_KEY not configured", "units_used": 0}

    handle_match = re.search(r"/@([a-zA-Z0-9_.-]+)", channel_url_or_handle)
    chan_match = re.search(r"/channel/(UC[a-zA-Z0-9_-]+)", channel_url_or_handle)

    params: dict[str, str] = {"part": "snippet,statistics,contentDetails", "key": api_key}
    if chan_match:
        params["id"] = chan_match.group(1)
    elif handle_match:
        params["forHandle"] = handle_match.group(1)
    else:
        return {"ok": False, "error": "Unsupported YouTube URL format (use /@handle or /channel/UC...)", "units_used": 0}

    units = 0
    with httpx.Client(timeout=10.0) as client:
        r = client.get(f"{YT_API}/channels", params=params)
        units += 1
        r.raise_for_status()
        items = r.json().get("items", [])
        if not items:
            return {"ok": False, "error": "Channel not found", "units_used": units}

        ch = items[0]
        uploads_id = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        stats = ch.get("statistics", {})

        pr = client.get(
            f"{YT_API}/playlistItems",
            params={"part": "contentDetails,snippet", "playlistId": uploads_id, "maxResults": 15, "key": api_key},
        )
        units += 1
        pr.raise_for_status()
        p_items = pr.json().get("items", [])
        video_ids = [i["contentDetails"]["videoId"] for i in p_items if i.get("contentDetails", {}).get("videoId")]

        long_90d = 0
        shorts_90d = 0
        dates: list[datetime] = []
        if video_ids:
            vr = client.get(
                f"{YT_API}/videos",
                params={"part": "contentDetails,snippet", "id": ",".join(video_ids), "key": api_key},
            )
            units += 1
            vr.raise_for_status()
            cutoff = datetime.now(timezone.utc) - timedelta(days=90)
            for v in vr.json().get("items", []):
                pub_raw = v["snippet"].get("publishedAt")
                if pub_raw:
                    dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                    dates.append(dt)
                    if dt >= cutoff:
                        dur = _parse_duration_seconds(v["contentDetails"].get("duration", ""))
                        if dur <= 65:
                            shorts_90d += 1
                        else:
                            long_90d += 1

        avg_gap = None
        if len(dates) >= 2:
            dates.sort(reverse=True)
            gaps = [(dates[i] - dates[i + 1]).days for i in range(len(dates) - 1)]
            avg_gap = round(sum(gaps) / max(len(gaps), 1), 1)

        return {
            "ok": True,
            "units_used": units,
            "youtube_channel_id": ch["id"],
            "youtube_subscribers": int(stats.get("subscriberCount", 0)),
            "total_videos": int(stats.get("videoCount", 0)),
            "long_form_last_90d": long_90d,
            "shorts_last_90d": shorts_90d,
            "avg_upload_gap_days": avg_gap,
        }
