from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models import Company, CompanyEvidenceFact, CompanyVideoProfile, Contact

TARGET_INDUSTRIES = {
    "Event Production": 30,
    "Wedding Production": 28,
    "Corporate Event Agency": 28,
    "AV & Live Events": 27,
    "Experiential Marketing": 26,
    "Event Design Studio": 25,
    "Event Videography": 29,
}

# Peak season months by region (target 6-8 weeks before backlog!)
PEAK_MONTHS = {
    "AE": [10, 11, 12, 1, 2, 3, 4],
    "US": [5, 6, 7, 8, 9, 10],
    "CA": [5, 6, 7, 8, 9, 10],
    "UK": [5, 6, 7, 8, 9],
    "EU": [5, 6, 7, 8, 9],
    "AU": [10, 11, 12, 1, 2, 3],
}


def get_peak_season_months(country_code: str) -> list[int]:
    return PEAK_MONTHS.get((country_code or "US").upper(), [5, 6, 7, 8, 9, 10])


def recommend_rk_package(video_profile: CompanyVideoProfile | None, company: Company) -> str:
    if video_profile and (video_profile.has_active_editor_job or ((video_profile.long_form_last_90d or 0) >= 4)):
        return "Monthly Partner ($1,199/mo · 16 cuts + 1 hero)"
    if (company.review_count or 0) >= 40 or (video_profile and (video_profile.total_videos or 0) >= 15):
        return "Creator 10-Pack ($690 · $69/edit)"
    if video_profile and (video_profile.shorts_last_90d or 0) <= 1:
        return "Viral 5-Pack Bundle ($375 · $75/edit)"
    return "Fast & Retention ($90/edit · 48h)"


def compute_lead_score(
    company: Company,
    contacts: list[Contact],
    video_profile: CompanyVideoProfile | None,
    facts: list[CompanyEvidenceFact],
) -> dict[str, Any]:
    """Deterministic 0-100 scoring rubric (Fit 30 + Activity 20 + Video Gap 30 + Contactability 20)."""
    fit = TARGET_INDUSTRIES.get(company.primary_industry, 15)
    if company.website_url:
        fit = min(30, fit + 2)
    else:
        fit = max(0, fit - 10)

    activity = 0
    if (company.review_count or 0) >= 50:
        activity += 10
    elif (company.review_count or 0) >= 15:
        activity += 6
    elif (company.review_count or 0) >= 3:
        activity += 3
    if (company.rating or 0) >= 4.5:
        activity += 5
    if len(facts) >= 2:
        activity += 5
    elif len(facts) == 1:
        activity += 2
    activity = min(20, activity)

    video_gap = 0
    video_reasons: list[str] = []
    if video_profile:
        if video_profile.has_active_editor_job:
            video_gap += 14
            video_reasons.append("Actively hiring video editor — overflow editing fit")
        if (video_profile.long_form_last_90d or 0) >= 1 and (video_profile.shorts_last_90d or 0) == 0:
            video_gap += 15
            video_reasons.append("Uploads long-form recaps with zero Shorts in last 90d")
        elif (video_profile.total_videos or 0) > 0 and (video_profile.shorts_last_90d or 0) <= 2:
            video_gap += 10
            video_reasons.append("Low short-form vertical reel cadence")
        if video_profile.avg_upload_gap_days and video_profile.avg_upload_gap_days > 21:
            video_gap += 6
            video_reasons.append(f"Average upload gap {video_profile.avg_upload_gap_days:.0f}d — backlog signal")
    else:
        # Established event company with no YouTube/video cadence audited yet
        if company.website_url:
            video_gap += 10
            video_reasons.append("Event business without active short-form YouTube presence")

    # Pre-peak seasonal boost (target 1-2 months before peak)
    month = datetime.now(timezone.utc).month
    peaks = get_peak_season_months(company.country_code)
    next_months = {((month) % 12) + 1, ((month + 1) % 12) + 1}
    if next_months & set(peaks):
        video_gap += 4
        video_reasons.append("Pre-peak event season approaching (ideal outreach window)")
    video_gap = min(30, video_gap)

    contactability = 0
    has_valid_email = any(c.email_normalized and c.email_verification_status != "INVALID" for c in contacts)
    has_exec = any(c.decision_maker_tier in ("OWNER_EXEC", "CREATIVE_DIR", "PRODUCER") for c in contacts)
    if has_valid_email:
        contactability += 12
    if has_exec:
        contactability += 5
    if company.instagram_handle or any(c.instagram_handle for c in contacts):
        contactability += 2
    if company.phone_e164:
        contactability += 1
    contactability = min(20, contactability)

    total = fit + activity + video_gap + contactability
    if company.outreach_status in ("DO_NOT_CONTACT", "EXISTING_CLIENT"):
        tier = "DISQUALIFIED"
    elif total >= 80:
        tier = "A_HOT"
    elif total >= 60:
        tier = "B_WARM"
    else:
        tier = "C_LOW"

    return {
        "total_score": total,
        "fit_score": fit,
        "activity_score": activity,
        "video_opportunity_score": video_gap,
        "contactability_score": contactability,
        "tier": tier,
        "recommended_package": recommend_rk_package(video_profile, company),
        "reasoning": {
            "video_signals": video_reasons,
            "has_valid_email": has_valid_email,
            "has_decision_maker": has_exec,
            "peak_season_months": peaks,
        },
    }
