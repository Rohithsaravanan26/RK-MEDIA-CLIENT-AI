from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class KillSwitchRequest(BaseModel):
    paused: bool
    reason: str = "Manual owner action"


class ExecutionModeRequest(BaseModel):
    mode: str = Field(pattern="^(MOCK|SHADOW|LIVE)$")


class DiscoveryJobRequest(BaseModel):
    countries: list[str] = Field(default_factory=lambda: ["US"])
    cities: list[str] = Field(default_factory=list)
    industries: list[str] = Field(default_factory=lambda: ["Event Production"])
    provider: str = "osm"
    max_results: int = Field(default=25, ge=1, le=200)


class MarkReachedRequest(BaseModel):
    channel: str = "INSTAGRAM_ASSISTED"
    status: str = Field(default="ALREADY_REACHED", pattern="^(ALREADY_REACHED|EXISTING_CLIENT|COOLDOWN|DO_NOT_CONTACT)$")
    cooldown_days: int | None = None
    notes: str = ""


class DraftGenerateRequest(BaseModel):
    company_id: str
    contact_id: str | None = None
    channel: str = "EMAIL"
    step_number: int = 1
    offer_angle: str = "FAST_RETENTION_90"


class DraftUpdateRequest(BaseModel):
    subject: str | None = None
    body_text: str | None = None


class CampaignStepInput(BaseModel):
    step_number: int
    delay_business_days: int = 0
    objective: str = "INTRO"
    subject_hint: str = ""
    template_guidance: str = ""
    require_owner_approval: bool = True


class CampaignCreateRequest(BaseModel):
    name: str
    channel: str = "EMAIL"
    target_countries: list[str] = Field(default_factory=lambda: ["US"])
    target_industries: list[str] = Field(default_factory=list)
    min_lead_score: int = Field(default=55, ge=0, le=100)
    lia_assessment_id: str | None = None
    max_new_leads_per_day: int = Field(default=20, ge=1, le=100)
    offer_angle: str = "FAST_RETENTION_90"
    steps: list[CampaignStepInput] = Field(default_factory=list)


class CampaignEnrollRequest(BaseModel):
    company_ids: list[str]


class ReplySimulateRequest(BaseModel):
    company_id: str
    from_email: str
    subject: str
    body_text: str
    channel: str = "EMAIL"


class ThreadReplyRequest(BaseModel):
    body_text: str
    subject: str | None = None


class ThreadReclassifyRequest(BaseModel):
    classification: str


class DealCreateRequest(BaseModel):
    company_id: str
    title: str
    stage: str = "DISCOVERED"
    video_volume_estimate: int = 5
    package_name: str = "Viral 5-Pack Bundle ($375)"
    estimated_monthly_value_usd: float = 375.0
    owner_notes: str = ""


class DealStageRequest(BaseModel):
    stage: str
    reason: str = ""


class SuppressionCreateRequest(BaseModel):
    scope: str = Field(default="EMAIL_HASH", pattern="^(EMAIL_HASH|DOMAIN|PHONE_HASH)$")
    value: str
    reason: str = "MANUAL_DNC"


class LIACreateRequest(BaseModel):
    title: str
    country_codes: list[str]
    purpose: str
    necessity_analysis: str
    balancing_test: str
    safeguards: str


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(APPROVED|REJECTED)$")
    notes: str = ""


class IntegrationConnectRequest(BaseModel):
    provider: str
    account_identifier: str
    sending_domain: str | None = None
    daily_quota_limit: int = 25
    credentials_json: dict[str, Any] = Field(default_factory=dict)


class BusinessSettingsUpdate(BaseModel):
    name: str | None = None
    tagline: str | None = None
    default_price_usd: float | None = None
    physical_postal_address: str | None = None
    portfolio_base_url: str | None = None
    whatsapp_number: str | None = None
    instagram_handle: str | None = None
    booking_url: str | None = None
    recontact_cooldown_days: int | None = None
    daily_api_budget_usd: float | None = None


class PortfolioAssetCreate(BaseModel):
    title: str
    category_slug: str
    aspect_ratio: str = "9:16"
    preview_url: str
    client_name: str | None = None
    client_region: str | None = None
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    reference_price_usd: float = 90.0
    featured: bool = False


class GenericMessage(BaseModel):
    message: str
    data: Any = None
    timestamp: datetime | None = None
