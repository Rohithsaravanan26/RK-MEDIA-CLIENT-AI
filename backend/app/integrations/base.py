from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DiscoveredBusiness:
    name: str
    industry: str
    country_code: str
    city: str | None = None
    website_url: str | None = None
    phone_e164: str | None = None
    instagram_handle: str | None = None
    email: str | None = None
    external_place_id: str | None = None
    rating: float | None = None
    review_count: int = 0
    timezone: str = "America/New_York"
    source: str = "osm"
    entity_type: str = "CORPORATE"
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class EmailSendResult:
    ok: bool
    external_message_id: str | None = None
    thread_id: str | None = None
    error: str | None = None
    mocked: bool = False
