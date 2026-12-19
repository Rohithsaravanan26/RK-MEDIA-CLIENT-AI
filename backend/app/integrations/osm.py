from __future__ import annotations

import httpx

from app.config import get_settings
from app.integrations.base import DiscoveredBusiness

COUNTRY_TIMEZONES = {
    "US": "America/New_York",
    "CA": "America/Toronto",
    "UK": "Europe/London",
    "GB": "Europe/London",
    "AU": "Australia/Sydney",
    "AE": "Asia/Dubai",
    "DE": "Europe/Berlin",
    "FR": "Europe/Paris",
    "NL": "Europe/Amsterdam",
    "ES": "Europe/Madrid",
    "IT": "Europe/Rome",
}

INDUSTRY_KEYWORDS = {
    "Event Production": "event",
    "Wedding Production": "wedding",
    "Corporate Event Agency": "conference|event",
    "AV & Live Events": "audio|lighting|stage|av",
    "Experiential Marketing": "marketing|agency|event",
    "Event Design Studio": "event|decor|design",
    "Event Videography": "video|film|production",
}


def discover_via_osm(countries: list[str], cities: list[str], industries: list[str], max_results: int = 25) -> list[DiscoveredBusiness]:
    """$0/mo OpenStreetMap Overpass discovery (no billing card or API key required)."""
    settings = get_settings()
    if not settings.enable_osm_discovery:
        return []

    target_countries = [c.upper() for c in (countries or ["US"])]
    country_code = target_countries[0]
    if country_code == "UK":
        country_code = "GB"
    regex = INDUSTRY_KEYWORDS.get(industries[0] if industries else "Event Production", "event")
    area_filter = f'area["ISO3166-1"="{country_code}"]["admin_level"="2"]->.searchArea;'
    if cities:
        city = cities[0].split(",")[0].strip().replace('"', "")
        area_filter = f'area["name"="{city}"]->.searchArea;'

    query = f"""
    [out:json][timeout:18];
    {area_filter}
    (
      node["name"~"{regex}",i]["website"](area.searchArea);
      way["name"~"{regex}",i]["website"](area.searchArea);
    );
    out center tags {min(max_results, 40)};
    """

    results: list[DiscoveredBusiness] = []
    with httpx.Client(timeout=20.0) as client:
        resp = client.post(
            "https://overpass-api.de/api/interpreter",
            data={"data": query},
            headers={"User-Agent": settings.osm_user_agent},
        )
        resp.raise_for_status()
        elements = resp.json().get("elements", [])

    for el in elements[:max_results]:
        tags = el.get("tags") or {}
        name = tags.get("name")
        if not name:
            continue
        results.append(
            DiscoveredBusiness(
                name=name,
                industry=industries[0] if industries else "Event Production",
                country_code="UK" if country_code == "GB" else country_code,
                city=tags.get("addr:city") or (cities[0] if cities else None),
                website_url=tags.get("website") or tags.get("contact:website"),
                phone_e164=tags.get("phone") or tags.get("contact:phone"),
                email=tags.get("email") or tags.get("contact:email"),
                instagram_handle=tags.get("contact:instagram"),
                external_place_id=f"osm:{el.get('type')}:{el.get('id')}",
                timezone=COUNTRY_TIMEZONES.get(country_code, "UTC"),
                source="osm_overpass",
            )
        )
    return results
