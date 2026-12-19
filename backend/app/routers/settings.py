from __future__ import annotations

import re

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import PortfolioAsset, User, Workspace
from app.schemas import BusinessSettingsUpdate, PortfolioAssetCreate
from app.security import get_current_user, require_roles
from app.services.embeddings import embed_text
from app.services.portfolio_sync import sync_live_portfolio

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/business")
def get_business_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    return {
        "name": ws.name,
        "tagline": ws.tagline,
        "execution_mode": ws.execution_mode,
        "global_paused": ws.global_paused,
        "default_price_usd": ws.default_price_usd,
        "pricing_packages": ws.pricing_packages_json,
        "supported_currencies": ws.supported_currencies_json,
        "physical_postal_address": ws.physical_postal_address,
        "portfolio_base_url": ws.portfolio_base_url,
        "whatsapp_number": ws.whatsapp_number,
        "instagram_handle": ws.instagram_handle,
        "booking_url": ws.booking_url,
        "recontact_cooldown_days": ws.recontact_cooldown_days,
        "daily_api_budget_usd": ws.daily_api_budget_usd,
    }


@router.patch("/business")
def update_business_settings(body: BusinessSettingsUpdate, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(ws, field, value)
    db.commit()
    return {"updated": True}


@router.get("/portfolio")
def list_portfolio(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(PortfolioAsset).where(PortfolioAsset.workspace_id == user.workspace_id).order_by(PortfolioAsset.featured.desc(), PortfolioAsset.category_slug.asc())
    ).scalars().all()
    return [
        {
            "id": a.id,
            "slug": a.slug,
            "title": a.title,
            "category_slug": a.category_slug,
            "client_name": a.client_name,
            "aspect_ratio": a.aspect_ratio,
            "preview_url": a.preview_url,
            "reference_price_usd": a.reference_price_usd,
            "featured": a.featured,
            "tags": a.tags_json,
        }
        for a in rows
    ]


@router.post("/portfolio")
def add_portfolio_asset(body: PortfolioAssetCreate, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    slug = re.sub(r"[^a-z0-9]+", "-", body.title.lower()).strip("-")
    asset = PortfolioAsset(
        workspace_id=user.workspace_id,
        slug=slug,
        title=body.title,
        category_slug=body.category_slug,
        aspect_ratio=body.aspect_ratio,
        preview_url=body.preview_url,
        client_name=body.client_name,
        client_region=body.client_region,
        description=body.description,
        tags_json=body.tags,
        reference_price_usd=body.reference_price_usd,
        featured=body.featured,
        embedding=embed_text(f"{body.title} {body.category_slug} {body.description} {' '.join(body.tags)}"),
    )
    db.add(asset)
    db.commit()
    return {"id": asset.id, "slug": asset.slug}


@router.post("/portfolio/sync")
def sync_portfolio(live_fetch: bool = False, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    res = sync_live_portfolio(db, user.workspace_id, live_fetch=live_fetch)
    db.commit()
    return res
