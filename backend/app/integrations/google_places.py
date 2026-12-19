from __future__ import annotations

import httpx

from app.config import get_settings
from app.integrations.base import DiscoveredBusiness

COUNTRY_TZ = {
    "US": "America/New_York",
    "UK": "Europe/London",
    "GB": "Europe/London",
    "CA": "America/Toronto",
    "AU": "Australia/Sydney",
    "AE": "Asia/Dubai",
    "DE": "Europe/Berlin",
    "FR": "Europe/Paris",
    "NL": "Europe/Amsterdam",
    "EU": "Europe/Berlin",
}


def discover_via_google_places(
    countries: list[str],
    cities: list[str],
    industries: list[str],
    max_results: int = 15,
) -> list[DiscoveredBusiness]:
    """Official Google Maps / Places API (New) Text Search."""
    s = get_settings()
    key = s.google_places_api_key or s.youtube_api_key
    if not key:
        raise ValueError("Set GOOGLE_PLACES_API_KEY in Render Environment (and enable 'Places API (New)' in Google Cloud Console).")

    cc = (countries[0] if countries else "US").upper()
    ind = industries[0] if industries else "Event Production"
    loc = cities[0] if cities else cc
    query = f"{ind} company in {loc}"

    with httpx.Client(timeout=15.0) as client:
        r = client.post(
            "https://places.googleapis.com/v1/places:searchText",
            headers={
                "X-Goog-Api-Key": key,
                "X-Goog-FieldMask": (
                    "places.id,places.displayName,places.websiteUri,"
                    "places.internationalPhoneNumber,places.rating,"
                    "places.userRatingCount,places.formattedAddress"
                ),
            },
            json={"textQuery": query, "maxResultCount": min(max(max_results, 1), 20)},
        )
        if r.status_code == 403:
            raise ValueError("Google Places API (New) is not enabled on this API key yet. Enable it in Google Cloud Console -> APIs & Services -> Library -> 'Places API (New)'.")
        r.raise_for_status()
        places = r.json().get("places") or []

    results: list[DiscoveredBusiness] = []
    for p in places:
        name = (p.get("displayName") or {}).get("text", "").strip()
        if not name:
            continue
        results.append(
            DiscoveredBusiness(
                name=name,
                industry=ind,
                country_code="UK" if cc == "GB" else cc,
                city=cities[0] if cities else None,
                website_url=p.get("websiteUri"),
                phone_e164=p.get("internationalPhoneNumber"),
                external_place_id=f"gplace:{p.get('id')}",
                rating=p.get("rating"),
                review_count=int(p.get("userRatingCount") or 0),
                timezone=COUNTRY_TZ.get(cc, "UTC"),
                source="google_places_api",
                raw_metadata={"address": p.get("formattedAddress", "")},
            )
        )
    return results


def discover_via_serper_maps(
    countries: list[str],
    cities: list[str],
    industries: list[str],
    max_results: int = 15,
) -> list[DiscoveredBusiness]:
    """Google Maps results via Serper.dev (2,500 free queries on signup, no credit card!)."""
    key = get_settings().serper_api_key
    if not key:
        raise ValueError("Set SERPER_API_KEY in Render Environment (free 2,500 Google Maps/Search queries at serper.dev, no credit card).")

    cc = (countries[0] if countries else "US").upper()
    ind = industries[0] if industries else "Event Production"
    loc = cities[0] if cities else cc
    query = f"{ind} {loc}"

    with httpx.Client(timeout=15.0) as client:
        r = client.post(
            "https://google.serper.dev/maps",
            headers={"X-API-KEY": key, "Content-Type": "application/json"},
            json={"q": query, "gl": "gb" if cc == "UK" else cc.lower()},
        )
        r.raise_for_status()
        places = (r.json().get("places") or [])[:max_results]

    results: list[DiscoveredBusiness] = []
    for p in places:
        name = (p.get("title") or "").strip()
        if not name:
            continue
        results.append(
            DiscoveredBusiness(
                name=name,
                industry=ind,
                country_code="UK" if cc == "GB" else cc,
                city=cities[0] if cities else None,
                website_url=p.get("website"),
                phone_e164=p.get("phoneNumber"),
                external_place_id=f"serper:{p.get('cid') or p.get('placeId') or name.lower()}",
                rating=p.get("rating"),
                review_count=int(p.get("ratingCount") or 0),
                timezone=COUNTRY_TZ.get(cc, "UTC"),
                source="serper_google_maps",
                raw_metadata={"address": p.get("address", ""), "category": p.get("type", "")},
            )
        )
    return results


def discover_via_serper_search(
    countries: list[str],
    cities: list[str],
    industries: list[str],
    max_results: int = 15,
) -> list[DiscoveredBusiness]:
    """Real Google Search organic results via Serper.dev (finds websites + Instagram handles!)."""
    key = get_settings().serper_api_key
    if not key:
        raise ValueError("Set SERPER_API_KEY in Render Environment (free 2,500 queries at serper.dev).")

    cc = (countries[0] if countries else "US").upper()
    ind = industries[0] if industries else "Event Production"
    loc = cities[0] if cities else cc
    query = f"{ind} company {loc}"

    with httpx.Client(timeout=15.0) as client:
        r = client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": key, "Content-Type": "application/json"},
            json={"q": query, "num": min(max(max_results, 1), 20), "gl": "gb" if cc == "UK" else cc.lower()},
        )
        r.raise_for_status()
        organic = r.json().get("organic") or []

    skip = ("yelp.com", "clutch.co", "theknot.com", "weddingwire", "facebook.com", "linkedin.com", "wikipedia.org", "reddit.com")
    results: list[DiscoveredBusiness] = []
    for item in organic:
        link = (item.get("link") or "").strip()
        title = (item.get("title") or "").split("|")[0].split("—")[0].split(" - ")[0].strip()
        if not link or not title or any(d in link.lower() for d in skip):
            continue
        ig = None
        if "instagram.com/" in link.lower():
            parts = link.split("instagram.com/", 1)[1].split("/")
            ig = parts[0].strip().lower() if parts else None
        results.append(
            DiscoveredBusiness(
                name=title[:120],
                industry=ind,
                country_code="UK" if cc == "GB" else cc,
                city=cities[0] if cities else None,
                website_url=None if ig else link,
                instagram_handle=ig,
                external_place_id=f"gsearch:{link[:160]}",
                timezone=COUNTRY_TZ.get(cc, "UTC"),
                source="serper_google_search",
                raw_metadata={"snippet": (item.get("snippet") or "")[:240]},
            )
        )
        if len(results) >= max_results:
            break
    return results
