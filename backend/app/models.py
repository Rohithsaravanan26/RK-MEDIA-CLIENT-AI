from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import get_settings
from app.db import Base, VectorType


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


_DIM = get_settings().embedding_dim


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="RK Media Works")
    tagline: Mapped[str] = mapped_column(String(200), default="Every Frame Has a Feeling.")
    execution_mode: Mapped[str] = mapped_column(String(16), default="MOCK")  # MOCK | SHADOW | LIVE
    global_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    default_price_usd: Mapped[float] = mapped_column(Float, default=90.0)
    pricing_packages_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    supported_currencies_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    physical_postal_address: Mapped[str] = mapped_column(Text, default="")
    portfolio_base_url: Mapped[str] = mapped_column(String(300), default="https://rk-media-works.vercel.app/global")
    whatsapp_number: Mapped[str] = mapped_column(String(32), default="917845012876")
    instagram_handle: Mapped[str] = mapped_column(String(80), default="rk.media.works")
    booking_url: Mapped[str] = mapped_column(String(300), default="")
    recontact_cooldown_days: Mapped[int] = mapped_column(Integer, default=90)
    daily_api_budget_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(24), default="OWNER")  # OWNER | ADMIN | OPERATOR | VIEWER
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ConnectedAccount(Base):
    __tablename__ = "connected_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    account_identifier: Mapped[str] = mapped_column(String(200), nullable=False)
    sending_domain: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE")  # WARMING|ACTIVE|COOLDOWN|PAUSED|ERROR|REVOKED
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    scopes_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    daily_quota_limit: Mapped[int] = mapped_column(Integer, default=25)
    hourly_quota_limit: Mapped[int] = mapped_column(Integer, default=6)
    warmup_day: Mapped[int] = mapped_column(Integer, default=1)
    bounce_rate_7d: Mapped[float] = mapped_column(Float, default=0.0)
    complaint_rate_7d: Mapped[float] = mapped_column(Float, default=0.0)
    consecutive_errors: Mapped[int] = mapped_column(Integer, default=0)
    circuit_open_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dns_health_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_health_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class DiscoveryJob(Base):
    __tablename__ = "discovery_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40), default="osm")
    filters_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="COMPLETED")
    items_found: Mapped[int] = mapped_column(Integer, default=0)
    items_created: Mapped[int] = mapped_column(Integer, default=0)
    items_deduped: Mapped[int] = mapped_column(Integer, default=0)
    items_already_reached: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    actual_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Company(Base):
    __tablename__ = "companies"
    __table_args__ = (
        Index("ix_companies_ws_country_ind", "workspace_id", "country_code", "primary_industry"),
        Index("ix_companies_ws_outreach", "workspace_id", "outreach_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    legal_name: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    canonical_domain: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    website_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    primary_industry: Mapped[str] = mapped_column(String(80), default="Event Production")
    country_code: Mapped[str] = mapped_column(String(8), default="US")
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="America/New_York")
    entity_type: Mapped[str] = mapped_column(String(24), default="CORPORATE")  # CORPORATE|SOLE_TRADER|UNKNOWN
    external_place_id: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    phone_e164: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    instagram_handle: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    source_attribution: Mapped[str] = mapped_column(String(80), default="osm")
    places_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="NEW")  # NEW|RESEARCHED|QUALIFIED|DISQUALIFIED|SUPPRESSED

    # Cross-channel anti-repeat fields synced from outreach_ledger
    outreach_status: Mapped[str] = mapped_column(String(32), default="NEVER_CONTACTED")
    # NEVER_CONTACTED|ALREADY_REACHED|IN_CONVERSATION|EXISTING_CLIENT|COOLDOWN|DO_NOT_CONTACT|RE_ENGAGE_ELIGIBLE
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_contacted_channel: Mapped[str | None] = mapped_column(String(40), nullable=True)
    touch_count: Mapped[int] = mapped_column(Integer, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    latest_score: Mapped[int] = mapped_column(Integer, default=0)
    latest_tier: Mapped[str] = mapped_column(String(20), default="UNSCORED")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    video_profile: Mapped[CompanyVideoProfile | None] = relationship(back_populates="company", uselist=False, cascade="all, delete-orphan")
    evidence_facts: Mapped[list[CompanyEvidenceFact]] = relationship(back_populates="company", cascade="all, delete-orphan")
    contacts: Mapped[list[Contact]] = relationship(back_populates="company", cascade="all, delete-orphan")


class CompanyVideoProfile(Base):
    __tablename__ = "company_video_profiles"

    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    youtube_channel_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    youtube_channel_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    youtube_subscribers: Mapped[int] = mapped_column(Integer, default=0)
    total_videos: Mapped[int] = mapped_column(Integer, default=0)
    long_form_last_90d: Mapped[int] = mapped_column(Integer, default=0)
    shorts_last_90d: Mapped[int] = mapped_column(Integer, default=0)
    avg_upload_gap_days: Mapped[float | None] = mapped_column(Float, nullable=True)
    has_active_editor_job: Mapped[bool] = mapped_column(Boolean, default=False)
    peak_season_months: Mapped[list[int]] = mapped_column(JSON, default=list)
    video_opportunity_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_package: Mapped[str] = mapped_column(String(60), default="Fast & Retention ($90/edit)")
    last_audited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    company: Mapped[Company] = relationship(back_populates="video_profile")


class CompanyEvidenceFact(Base):
    __tablename__ = "company_evidence_facts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    fact_type: Mapped[str] = mapped_column(String(32), nullable=False)  # EVENT|SERVICE|VIDEO_ACTIVITY|HIRING|TEAM|REVIEW_THEME|SEASONALITY
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[str] = mapped_column(String(500), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="WEBSITE")
    verbatim_snippet: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.8)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    company: Mapped[Company] = relationship(back_populates="evidence_facts")


class Contact(Base):
    __tablename__ = "contacts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    full_name: Mapped[str] = mapped_column(String(160), default="Team")
    first_name: Mapped[str] = mapped_column(String(80), default="Team")
    role_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decision_maker_tier: Mapped[str] = mapped_column(String(32), default="GENERAL_INBOX")
    email_normalized: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    email_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    email_verification_status: Mapped[str] = mapped_column(String(24), default="UNKNOWN")  # VALID|MX_OK|INVALID|RISKY|UNKNOWN
    email_source: Mapped[str] = mapped_column(String(40), default="CONSPICUOUSLY_PUBLISHED")
    phone_e164: Mapped[str | None] = mapped_column(String(40), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(400), nullable=True)
    instagram_handle: Mapped[str | None] = mapped_column(String(120), nullable=True)
    preferred_channel: Mapped[str] = mapped_column(String(32), default="EMAIL")
    is_suppressed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_erased: Mapped[bool] = mapped_column(Boolean, default=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    company: Mapped[Company] = relationship(back_populates="contacts")


class LeadScore(Base):
    __tablename__ = "lead_scores"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    rubric_version: Mapped[str] = mapped_column(String(20), default="v1.0")
    total_score: Mapped[int] = mapped_column(Integer, default=0)
    fit_score: Mapped[int] = mapped_column(Integer, default=0)
    activity_score: Mapped[int] = mapped_column(Integer, default=0)
    video_opportunity_score: Mapped[int] = mapped_column(Integer, default=0)
    contactability_score: Mapped[int] = mapped_column(Integer, default=0)
    tier: Mapped[str] = mapped_column(String(20), default="C_LOW")  # A_HOT|B_WARM|C_LOW|DISQUALIFIED
    reasoning_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class OutreachLedger(Base):
    """Cross-channel company-level history preventing repeated outreach."""
    __tablename__ = "outreach_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String(40), nullable=False)
    # EMAIL|WHATSAPP_ASSISTED|WHATSAPP_CLOUD|INSTAGRAM_ASSISTED|INSTAGRAM_API|LINKEDIN_ASSISTED|MANUAL_IMPORT
    direction: Mapped[str] = mapped_column(String(16), default="OUTBOUND")
    source: Mapped[str] = mapped_column(String(32), default="CAMPAIGN")
    external_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), default="SENT")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    contacted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class PortfolioAsset(Base):
    __tablename__ = "portfolio_assets"
    __table_args__ = (UniqueConstraint("workspace_id", "slug", name="uq_portfolio_ws_slug"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(180), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    category_slug: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    client_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    client_region: Mapped[str | None] = mapped_column(String(100), nullable=True)
    drive_file_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16")
    preview_url: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    reference_price_usd: Mapped[float] = mapped_column(Float, default=90.0)
    featured: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    embedding: Mapped[list[float] | None] = mapped_column(VectorType(_DIM), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PortfolioClickEvent(Base):
    __tablename__ = "portfolio_click_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    tracking_token: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    company_id: Mapped[str | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    enrollment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    target_url: Mapped[str] = mapped_column(String(600), nullable=False)
    is_pricing_intent: Mapped[bool] = mapped_column(Boolean, default=False)
    user_agent_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    clicked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class LIAssessment(Base):
    __tablename__ = "lia_assessments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    country_codes_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    purpose: Mapped[str] = mapped_column(Text, nullable=False)
    necessity_analysis: Mapped[str] = mapped_column(Text, nullable=False)
    balancing_test: Mapped[str] = mapped_column(Text, nullable=False)
    safeguards: Mapped[str] = mapped_column(Text, nullable=False)
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="DRAFT")  # DRAFT|PENDING_APPROVAL|ACTIVE|PAUSED|COMPLETED|ARCHIVED
    channel: Mapped[str] = mapped_column(String(32), default="EMAIL")
    target_countries_json: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["US"])
    target_industries_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    min_lead_score: Mapped[int] = mapped_column(Integer, default=60)
    lia_assessment_id: Mapped[str | None] = mapped_column(ForeignKey("lia_assessments.id", ondelete="SET NULL"), nullable=True)
    send_window_json: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        default=lambda: {"days": [1, 2, 3, 4], "start_hour": 9, "end_hour": 12, "skip_weekends": True},
    )
    max_new_leads_per_day: Mapped[int] = mapped_column(Integer, default=20)
    offer_angle: Mapped[str] = mapped_column(String(80), default="FAST_RETENTION_90")
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    steps: Mapped[list[CampaignStep]] = relationship(back_populates="campaign", order_by="CampaignStep.step_number", cascade="all, delete-orphan")


class CampaignStep(Base):
    __tablename__ = "campaign_steps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    step_number: Mapped[int] = mapped_column(Integer, nullable=False)
    delay_business_days: Mapped[int] = mapped_column(Integer, default=0)
    objective: Mapped[str] = mapped_column(String(40), default="INTRO")  # INTRO|CASE_STUDY_PROOF|VALUE_DROP|SOFT_BREAKUP
    subject_hint: Mapped[str] = mapped_column(String(200), default="")
    template_guidance: Mapped[str] = mapped_column(Text, default="")
    require_owner_approval: Mapped[bool] = mapped_column(Boolean, default=True)

    campaign: Mapped[Campaign] = relationship(back_populates="steps")


class CampaignEnrollment(Base):
    __tablename__ = "campaign_enrollments"
    __table_args__ = (UniqueConstraint("campaign_id", "contact_id", name="uq_enroll_campaign_contact"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    state: Mapped[str] = mapped_column(String(32), default="QUEUED")
    # QUEUED|AWAITING_APPROVAL|ACTIVE|PAUSED_REPLY|PAUSED_MEETING|OPTED_OUT|BOUNCED|COMPLETED|STOPPED_COMPLIANCE
    current_step: Mapped[int] = mapped_column(Integer, default=1)
    next_action_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    stop_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    assigned_account_id: Mapped[str | None] = mapped_column(ForeignKey("connected_accounts.id", ondelete="SET NULL"), nullable=True)
    tracking_token: Mapped[str] = mapped_column(String(64), unique=True, default=lambda: uuid.uuid4().hex[:20])
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class MessageDraft(Base):
    __tablename__ = "message_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    enrollment_id: Mapped[str | None] = mapped_column(ForeignKey("campaign_enrollments.id", ondelete="SET NULL"), nullable=True)
    step_number: Mapped[int] = mapped_column(Integer, default=1)
    channel: Mapped[str] = mapped_column(String(32), default="EMAIL")
    subject: Mapped[str] = mapped_column(String(250), default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    cited_fact_ids_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    matched_portfolio_asset_id: Mapped[str | None] = mapped_column(ForeignKey("portfolio_assets.id", ondelete="SET NULL"), nullable=True)
    tracked_portfolio_url: Mapped[str | None] = mapped_column(String(600), nullable=True)
    quote_link_url: Mapped[str | None] = mapped_column(String(600), nullable=True)
    validation_status: Mapped[str] = mapped_column(String(32), default="PENDING")
    # PENDING|PASSED|FAILED_CITATION|FAILED_COMPLIANCE|APPROVED|REJECTED|SENT
    validation_issues_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    model_used: Mapped[str] = mapped_column(String(80), default="mock")
    approved_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AssistedActionQueue(Base):
    __tablename__ = "assisted_action_queue"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)  # INSTAGRAM_ASSISTED|WHATSAPP_ASSISTED|LINKEDIN_ASSISTED|CONTACT_ENRICH
    draft_text: Mapped[str] = mapped_column(Text, default="")
    action_url: Mapped[str | None] = mapped_column(String(700), nullable=True)
    priority_score: Mapped[int] = mapped_column(Integer, default=50)
    status: Mapped[str] = mapped_column(String(24), default="PENDING")  # PENDING|SENT_CONFIRMED|SKIPPED
    completed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Thread(Base):
    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String(32), default="EMAIL")
    external_thread_id: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    subject: Mapped[str] = mapped_column(String(250), default="")
    latest_classification: Mapped[str] = mapped_column(String(32), default="OTHER")
    # INTERESTED|PRICING_REQUEST|PORTFOLIO_REQUEST|MEETING_REQUEST|NOT_INTERESTED|UNSUBSCRIBE|BOUNCE|OUT_OF_OFFICE|OTHER
    sentiment_score: Mapped[float] = mapped_column(Float, default=0.0)
    suggested_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    requires_owner_action: Mapped[bool] = mapped_column(Boolean, default=False)
    unread_count: Mapped[int] = mapped_column(Integer, default=0)
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    messages: Mapped[list[Message]] = relationship(back_populates="thread", order_by="Message.sent_at", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    thread_id: Mapped[str] = mapped_column(ForeignKey("threads.id", ondelete="CASCADE"), index=True)
    enrollment_id: Mapped[str | None] = mapped_column(ForeignKey("campaign_enrollments.id", ondelete="SET NULL"), nullable=True)
    connected_account_id: Mapped[str | None] = mapped_column(ForeignKey("connected_accounts.id", ondelete="SET NULL"), nullable=True)
    direction: Mapped[str] = mapped_column(String(16), default="OUTBOUND")  # OUTBOUND|INBOUND
    channel: Mapped[str] = mapped_column(String(32), default="EMAIL")
    external_message_id: Mapped[str] = mapped_column(String(255), unique=True, default=_uuid)
    from_addr: Mapped[str] = mapped_column(String(255), default="")
    to_addr: Mapped[str] = mapped_column(String(255), default="")
    subject: Mapped[str] = mapped_column(String(250), default="")
    body_text: Mapped[str] = mapped_column(Text, default="")
    classification_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    delivery_status: Mapped[str] = mapped_column(String(24), default="SENT")
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    thread: Mapped[Thread] = relationship(back_populates="messages")


class PipelineDeal(Base):
    __tablename__ = "pipeline_deals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    primary_contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), default="DISCOVERED")
    # DISCOVERED|QUALIFIED|CONTACTED|INTERESTED|MEETING_BOOKED|PROPOSAL_SENT|WON|LOST
    video_volume_estimate: Mapped[int] = mapped_column(Integer, default=5)
    estimated_monthly_value_usd: Mapped[float] = mapped_column(Float, default=375.0)
    package_name: Mapped[str] = mapped_column(String(80), default="Viral 5-Pack Bundle ($375)")
    meeting_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    proposal_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    lost_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    owner_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class DealStageHistory(Base):
    __tablename__ = "deal_stage_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    deal_id: Mapped[str] = mapped_column(ForeignKey("pipeline_deals.id", ondelete="CASCADE"), index=True)
    from_stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(16), default="SYSTEM")
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SuppressionEntry(Base):
    __tablename__ = "suppression_entries"
    __table_args__ = (UniqueConstraint("workspace_id", "scope", "value_hash", name="uq_suppression_ws_scope_hash"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(24), default="EMAIL_HASH")  # EMAIL_HASH|DOMAIN|PHONE_HASH
    value_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    display_hint: Mapped[str] = mapped_column(String(120), default="***")
    reason: Mapped[str] = mapped_column(String(40), default="UNSUBSCRIBE")
    source: Mapped[str] = mapped_column(String(60), default="SYSTEM")
    permanent: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    contact_id: Mapped[str] = mapped_column(ForeignKey("contacts.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(32), default="EMAIL")
    lawful_basis: Mapped[str] = mapped_column(String(40), nullable=False)
    evidence_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    policy_version: Mapped[str] = mapped_column(String(20), default="2026.1")
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    request_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(40), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="PENDING")  # PENDING|APPROVED|REJECTED
    decided_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    severity: Mapped[str] = mapped_column(String(16), default="INFO")  # INFO|OPPORTUNITY|WARNING|CRITICAL
    category: Mapped[str] = mapped_column(String(32), default="SYSTEM")
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    body: Mapped[str] = mapped_column(Text, default="")
    entity_ref_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    dispatched_channels_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class RateLimitEvent(Base):
    __tablename__ = "rate_limit_events"
    __table_args__ = (Index("ix_rl_acct_ts", "account_id", "recorded_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(32), default="SEND")
    units: Mapped[int] = mapped_column(Integer, default=1)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", index=True)  # PENDING|PROCESSING|DONE|DEAD_LETTER
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    next_retry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditLog(Base):
    """Append-only SHA-256 hash-chained audit trail."""
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(String(36), index=True)
    seq: Mapped[int] = mapped_column(Integer, index=True, default=0)
    actor_type: Mapped[str] = mapped_column(String(16), default="SYSTEM")  # USER|AGENT|SYSTEM|WEBHOOK
    actor_id: Mapped[str] = mapped_column(String(80), default="system")
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(60), default="")
    resource_id: Mapped[str] = mapped_column(String(80), default="")
    policy_decision: Mapped[str] = mapped_column(String(40), default="ALLOW")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), default="0" * 64)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CostLedger(Base):
    __tablename__ = "cost_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    units: Mapped[int] = mapped_column(Integer, default=1)
    estimated_usd: Mapped[float] = mapped_column(Float, default=0.0)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
