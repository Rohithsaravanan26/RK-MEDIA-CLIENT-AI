from __future__ import annotations

import uuid

from app.integrations.base import DiscoveredBusiness, EmailSendResult

MOCK_CATALOG: list[DiscoveredBusiness] = [
    DiscoveredBusiness(
        name="Velvet Stage Events",
        industry="Event Production",
        country_code="US",
        city="Austin, TX",
        website_url="https://velvetstageevents.example.com",
        phone_e164="+15125550141",
        instagram_handle="velvetstageevents",
        email="bookings@velvetstageevents.example.com",
        external_place_id="mock-osm-us-1",
        rating=4.8,
        review_count=64,
        timezone="America/Chicago",
        source="mock_osm",
    ),
    DiscoveredBusiness(
        name="Crown & Marigold Weddings",
        industry="Wedding Production",
        country_code="UK",
        city="London",
        website_url="https://crownmarigold.example.co.uk",
        phone_e164="+442079460921",
        instagram_handle="crownmarigoldweddings",
        email="studio@crownmarigold.example.co.uk",
        external_place_id="mock-osm-uk-1",
        rating=4.9,
        review_count=82,
        timezone="Europe/London",
        source="mock_osm",
    ),
    DiscoveredBusiness(
        name="Aurora AV & Live",
        industry="AV & Live Events",
        country_code="CA",
        city="Toronto",
        website_url="https://auroraavlive.example.ca",
        phone_e164="+14165550199",
        instagram_handle="auroraavlive",
        email="hello@auroraavlive.example.ca",
        external_place_id="mock-osm-ca-1",
        rating=4.7,
        review_count=41,
        timezone="America/Toronto",
        source="mock_osm",
    ),
    DiscoveredBusiness(
        name="Harbourline Experiential",
        industry="Experiential Marketing",
        country_code="AU",
        city="Sydney",
        website_url="https://harbourlineexp.example.com.au",
        phone_e164="+61290001234",
        instagram_handle="harbourlineexp",
        email="producer@harbourlineexp.example.com.au",
        external_place_id="mock-osm-au-1",
        rating=4.8,
        review_count=38,
        timezone="Australia/Sydney",
        source="mock_osm",
    ),
    DiscoveredBusiness(
        name="Mirage Gala Productions",
        industry="Corporate Event Agency",
        country_code="AE",
        city="Dubai",
        website_url="https://miragegalas.example.ae",
        phone_e164="+97145550188",
        instagram_handle="miragegalasdubai",
        email="events@miragegalas.example.ae",
        external_place_id="mock-osm-ae-1",
        rating=4.9,
        review_count=95,
        timezone="Asia/Dubai",
        source="mock_osm",
    ),
    DiscoveredBusiness(
        name="Klangwerk Event Design",
        industry="Event Design Studio",
        country_code="DE",
        city="Berlin",
        website_url="https://klangwerk-design.example.de",
        phone_e164="+49305550123",
        instagram_handle="klangwerkdesign",
        email="kontakt@klangwerk-design.example.de",
        external_place_id="mock-osm-eu-1",
        rating=4.6,
        review_count=29,
        timezone="Europe/Berlin",
        source="mock_osm",
    ),
    DiscoveredBusiness(
        name="SummitFrame Event Films",
        industry="Event Videography",
        country_code="US",
        city="Chicago, IL",
        website_url="https://summitframefilms.example.com",
        phone_e164="+13125550172",
        instagram_handle="summitframefilms",
        email="alex@summitframefilms.example.com",
        external_place_id="mock-osm-us-2",
        rating=4.9,
        review_count=53,
        timezone="America/Chicago",
        source="mock_osm",
    ),
]


def mock_discover(countries: list[str], industries: list[str], max_results: int = 25) -> list[DiscoveredBusiness]:
    c_set = {c.upper() for c in countries} if countries else set()
    i_set = {i.lower() for i in industries} if industries else set()
    results = []
    for biz in MOCK_CATALOG:
        c_ok = (not c_set) or (biz.country_code in c_set) or ("EU" in c_set and biz.country_code in {"DE", "FR", "NL", "ES", "IT"})
        i_ok = (not i_set) or (biz.industry.lower() in i_set) or ("all" in i_set)
        if c_ok and i_ok:
            results.append(biz)
    if not results:
        results = list(MOCK_CATALOG)
    return results[:max_results]


def mock_send_email(to_addr: str, subject: str, body_text: str) -> EmailSendResult:
    return EmailSendResult(
        ok=True,
        external_message_id=f"mock-msg-{uuid.uuid4().hex[:12]}",
        thread_id=f"mock-thr-{uuid.uuid4().hex[:10]}",
        mocked=True,
    )
