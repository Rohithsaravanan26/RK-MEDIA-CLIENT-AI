from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
POLICY_DIR = ROOT_DIR / "policy_packs"
if not POLICY_DIR.exists():
    POLICY_DIR = Path(__file__).resolve().parents[1] / "policy_packs"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "RK Media Works Acquisition Engine"
    environment: str = "development"
    execution_mode: Literal["MOCK", "SHADOW", "LIVE"] = "MOCK"

    # Security
    secret_key: str = "dev-insecure-secret-key-change-in-production-32chars"
    token_encryption_key: str = "dev-insecure-encryption-key-change-in-prod-32b"
    suppression_salt: str = "dev-suppression-salt-rk-media-works-2026"
    internal_tick_secret: str = "dev-internal-tick-hmac-secret-2026"
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    public_base_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    cors_origins: str = "http://localhost:3000"

    # Initial owner seed
    owner_email: str = "owner@rkmediaworks.local"
    owner_password: str = "ChangeMeNow!2026"
    owner_name: str = "RK Media Works Owner"

    # Database & vectors
    database_url: str = "sqlite:///./rk_media_engine.db"
    embedding_dim: int = 384
    redis_url: str = ""

    # Free-tier AI chain (verified live IDs)
    gemini_api_key: str = ""
    gemini_model_fast: str = "gemini-3.5-flash-lite"
    gemini_model_balanced: str = "gemini-3.5-flash-lite"
    gemini_model_pro: str = "gemini-3.5-flash"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    ollama_base_url: str = ""

    # $0 Discovery & enrichment
    enable_osm_discovery: bool = True
    osm_user_agent: str = "RKMediaWorksEngine/1.0 (https://rk-media-works.vercel.app)"
    youtube_api_key: str = ""
    youtube_daily_quota_limit: int = 9500
    enable_google_places: bool = False
    google_places_api_key: str = ""
    serper_api_key: str = ""
    hunter_api_key: str = ""

    # Gmail OAuth
    google_oauth_client_id: str = ""
    google_oauth_client_secret: str = ""
    google_oauth_redirect_uri: str = "http://localhost:8000/api/v1/integrations/gmail/oauth/callback"
    gmail_default_daily_cap: int = 25

    # Free Telegram alerts
    telegram_bot_token: str = ""
    telegram_owner_chat_id: str = ""

    # Free Cal.com booking webhooks
    calcom_webhook_secret: str = ""
    calcom_booking_url: str = ""

    # Meta reactive-only official API (no cold DMs)
    meta_app_secret: str = ""
    meta_verify_token: str = ""
    meta_page_access_token: str = ""

    # Brand & compliance defaults
    physical_postal_address: str = "RK Media Works — Update Business Address Before LIVE Mode"
    portfolio_base_url: str = "https://rk-media-works.vercel.app/global"
    default_price_usd: float = 90.0
    whatsapp_business_number: str = "917845012876"
    instagram_handle: str = "rk.media.works"
    recontact_cooldown_days: int = 90
    daily_api_budget_usd: float = 0.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith(("postgres://", "postgresql"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
