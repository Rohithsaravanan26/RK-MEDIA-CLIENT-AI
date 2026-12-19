from __future__ import annotations

from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.config import get_settings
from app.integrations.base import DiscoveredBusiness
from app.integrations.google_places import (
    discover_hiring_video_editors,
    discover_instagram_agencies,
    discover_live_event_organizers,
    discover_photography_partners,
    discover_via_directories,
    discover_via_google_places,
    discover_via_serper_maps,
    discover_via_serper_search,
)
from app.integrations.mocks import mock_discover
from app.integrations.osm import discover_via_osm
from app.integrations.youtube import discover_event_companies_via_youtube
from app.models import Company, CompanyEvidenceFact, CompanyVideoProfile, Contact, CostLedger, DiscoveryJob, Workspace
from app.security import salted_hash
from app.services.contacts import classify_email_syntax_and_mx
from app.services.outreach_ledger import normalize_domain, normalize_ig


def _fuzzy_match_company(db: Session, workspace_id: str, name: str, country_code: str) -> Company | None:
    target = name.strip().lower()
    candidates = db.execute(
        select(Company).where(Company.workspace_id == workspace_id, Company.country_code == country_code.upper())
    ).scalars().all()
    for c in candidates:
        ratio = SequenceMatcher(None, target, c.display_name.lower()).ratio()
        if ratio >= 0.88:
            return c
    return None


def find_existing_company(db: Session, workspace_id: str, biz: DiscoveredBusiness) -> Company | None:
    if biz.external_place_id:
        row = db.execute(
            select(Company).where(Company.workspace_id == workspace_id, Company.external_place_id == biz.external_place_id)
        ).scalar_one_or_none()
        if row:
            return row
    dom = normalize_domain(biz.website_url)
    if dom:
        row = db.execute(
            select(Company).where(Company.workspace_id == workspace_id, Company.canonical_domain == dom)
        ).scalar_one_or_none()
        if row:
            return row
    ig = normalize_ig(biz.instagram_handle)
    if ig:
        row = db.execute(
            select(Company).where(Company.workspace_id == workspace_id, Company.instagram_handle == ig)
        ).scalar_one_or_none()
        if row:
            return row
    if biz.phone_e164:
        row = db.execute(
            select(Company).where(Company.workspace_id == workspace_id, Company.phone_e164 == biz.phone_e164)
        ).scalar_one_or_none()
        if row:
            return row
    return _fuzzy_match_company(db, workspace_id, biz.name, biz.country_code)


def run_discovery_job(
    db: Session,
    workspace: Workspace,
    *,
    countries: list[str],
    cities: list[str],
    industries: list[str],
    provider: str = "osm",
    max_results: int = 25,
    actor_id: str = "system",
) -> DiscoveryJob:
    s = get_settings()
    job = DiscoveryJob(
        workspace_id=workspace.id,
        provider=provider,
        filters_json={"countries": countries, "cities": cities, "industries": industries, "max_results": max_results},
        status="RUNNING",
    )
    db.add(job)
    db.flush()

    try:
        if provider == "mock":
            found = mock_discover(countries, industries, max_results=max_results)
        elif provider == "youtube":
            found = discover_event_companies_via_youtube(countries, cities, industries, max_results=max_results)
        elif provider == "google_places":
            found = discover_via_google_places(countries, cities, industries, max_results=max_results)
        elif provider == "serper_maps":
            found = discover_via_serper_maps(countries, cities, industries, max_results=max_results)
        elif provider == "serper_search":
            found = discover_via_serper_search(countries, cities, industries, max_results=max_results)
        elif provider == "serper_directories":
            found = discover_via_directories(countries, cities, industries, max_results=max_results)
        elif provider == "serper_hiring":
            found = discover_hiring_video_editors(countries, cities, industries, max_results=max_results)
        elif provider == "serper_photographers":
            found = discover_photography_partners(countries, cities, industries, max_results=max_results)
        elif provider == "serper_instagram":
            found = discover_instagram_agencies(countries, cities, industries, max_results=max_results)
        elif provider == "serper_events":
            found = discover_live_event_organizers(countries, cities, industries, max_results=max_results)
        elif provider == "osm":
            found = discover_via_osm(countries, cities, industries, max_results=max_results)
        else:
            raise ValueError(f"Unsupported discovery provider '{provider}'.")

        created = 0
        deduped = 0
        already_reached = 0
        for biz in found:
            existing = find_existing_company(db, workspace.id, biz)
            if existing:
                deduped += 1
                if existing.outreach_status not in ("NEVER_CONTACTED", "RE_ENGAGE_ELIGIBLE"):
                    already_reached += 1
                continue

            dom = normalize_domain(biz.website_url)
            ig = normalize_ig(biz.instagram_handle)
            comp = Company(
                workspace_id=workspace.id,
                legal_name=biz.name,
                display_name=biz.name,
                canonical_domain=dom,
                website_url=biz.website_url,
                primary_industry=biz.industry,
                country_code=biz.country_code.upper(),
                city=biz.city,
                timezone=biz.timezone,
                entity_type=biz.entity_type,
                external_place_id=biz.external_place_id,
                rating=biz.rating,
                review_count=biz.review_count,
                phone_e164=biz.phone_e164,
                instagram_handle=ig,
                source_attribution=biz.source,
                places_refreshed_at=datetime.now(timezone.utc),
                status="NEW",
                outreach_status="NEVER_CONTACTED",
            )
            db.add(comp)
            db.flush()

            # Store YouTube metadata or hiring intent signal immediately when discovered
            meta = biz.raw_metadata or {}
            if meta.get("youtube_channel_id") or meta.get("has_active_editor_job"):
                db.add(
                    CompanyVideoProfile(
                        company_id=comp.id,
                        youtube_channel_id=meta.get("youtube_channel_id"),
                        youtube_channel_url=meta.get("youtube_channel_url"),
                        youtube_subscribers=int(meta.get("youtube_subscribers") or 0),
                        total_videos=int(meta.get("total_videos") or 0),
                        has_active_editor_job=bool(meta.get("has_active_editor_job")),
                    )
                )
            if meta.get("has_active_editor_job"):
                db.add(
                    CompanyEvidenceFact(
                        company_id=comp.id,
                        fact_type="HIRING",
                        claim_text=f"{biz.name} appeared in public listings seeking video/reels editing support.",
                        source_url=biz.website_url or "https://google.com",
                        source_type="GOOGLE_SEARCH",
                        verbatim_snippet=str(meta.get("snippet", ""))[:260],
                        confidence=0.85,
                    )
                )
            if meta.get("bio_excerpt"):
                db.add(
                    CompanyEvidenceFact(
                        company_id=comp.id,
                        fact_type="VIDEO_ACTIVITY",
                        claim_text=f"{biz.name} runs an active YouTube channel ({meta.get('total_videos', 0)} videos, {meta.get('youtube_subscribers', 0)} subscribers).",
                        source_url=meta.get("youtube_channel_url") or "https://www.youtube.com",
                        source_type="YOUTUBE",
                        verbatim_snippet=str(meta.get("bio_excerpt"))[:260],
                        confidence=0.95,
                    )
                )

            if biz.email:
                email_norm = biz.email.strip().lower()
                check_status = classify_email_syntax_and_mx(email_norm, check_dns=(workspace.execution_mode != "MOCK"))
                db.add(
                    Contact(
                        company_id=comp.id,
                        full_name="Bookings Team",
                        first_name="Team",
                        role_title="Production / Bookings",
                        decision_maker_tier="PRODUCER",
                        email_normalized=email_norm,
                        email_hash=salted_hash(email_norm),
                        email_verification_status=check_status,
                        email_source="CONSPICUOUSLY_PUBLISHED",
                        phone_e164=biz.phone_e164,
                        instagram_handle=ig,
                    )
                )
            created += 1

        job.items_found = len(found)
        job.items_created = created
        job.items_deduped = deduped
        job.items_already_reached = already_reached
        job.status = "COMPLETED"
        job.actual_cost_usd = 0.0  # $0/mo OSM/mock
        job.completed_at = datetime.now(timezone.utc)

        db.add(CostLedger(workspace_id=workspace.id, provider=provider, operation="discovery_job", units=len(found), estimated_usd=0.0))
        record_audit(
            db,
            workspace_id=workspace.id,
            actor_id=actor_id,
            action="DISCOVERY_JOB_COMPLETED",
            resource_type="discovery_job",
            resource_id=job.id,
            metadata={"found": len(found), "created": created, "deduped": deduped, "already_reached": already_reached, "mode": s.execution_mode},
        )
        db.flush()
        return job
    except Exception as exc:
        job.status = "FAILED"
        job.error_message = str(exc)[:400]
        job.completed_at = datetime.now(timezone.utc)
        db.flush()
        raise
