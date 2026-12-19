from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PortfolioAsset
from app.services.embeddings import embed_text

SEED_FILE = Path(__file__).resolve().parents[1] / "data" / "rk_portfolio_seed.json"
LIVE_WORK_URL = "https://rk-media-works.vercel.app/global/work?category=all"


def load_portfolio_seed_items() -> list[dict[str, Any]]:
    if not SEED_FILE.exists():
        return []
    return json.loads(SEED_FILE.read_text(encoding="utf-8"))


def upsert_portfolio_items(db: Session, workspace_id: str, items: list[dict[str, Any]]) -> dict[str, int]:
    created = 0
    updated = 0
    for it in items:
        slug = it.get("slug") or re.sub(r"[^a-z0-9]+", "-", (it.get("title") or "item").lower()).strip("-")
        existing = db.execute(
            select(PortfolioAsset).where(PortfolioAsset.workspace_id == workspace_id, PortfolioAsset.slug == slug)
        ).scalar_one_or_none()
        cat = it.get("category_slug") or "event-edits"
        text_for_vec = f"{it.get('title', '')} {cat} {it.get('description', '')} {' '.join(it.get('tags') or [])}"
        if existing:
            existing.title = it.get("title") or existing.title
            existing.category_slug = cat
            existing.aspect_ratio = it.get("aspect_ratio") or existing.aspect_ratio
            existing.preview_url = it.get("preview_url") or f"https://rk-media-works.vercel.app/global/work?category={cat}"
            existing.featured = bool(it.get("featured", existing.featured))
            existing.tags_json = it.get("tags") or existing.tags_json
            if not existing.embedding:
                existing.embedding = embed_text(text_for_vec)
            updated += 1
        else:
            db.add(
                PortfolioAsset(
                    workspace_id=workspace_id,
                    slug=slug,
                    title=it.get("title") or slug,
                    category_slug=cat,
                    client_name="HPDJ Events" if "hpdj" in (it.get("title") or "").lower() else it.get("client_name"),
                    drive_file_id=it.get("drive_file_id"),
                    aspect_ratio=it.get("aspect_ratio") or "9:16",
                    preview_url=it.get("preview_url") or f"https://rk-media-works.vercel.app/global/work?category={cat}",
                    description=it.get("description") or "",
                    tags_json=it.get("tags") or [],
                    reference_price_usd=90.0,
                    featured=bool(it.get("featured", False)),
                    embedding=embed_text(text_for_vec),
                )
            )
            created += 1
    db.flush()
    return {"created": created, "updated": updated}


def sync_live_portfolio(db: Session, workspace_id: str, live_fetch: bool = False) -> dict[str, Any]:
    """Syncs RK Media Works edits from live site (if enabled) or verified local seed snapshot."""
    items: list[dict[str, Any]] = []
    source = "verified_seed_snapshot"
    if live_fetch:
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.get(LIVE_WORK_URL)
                r.raise_for_status()
            pushes = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', r.text, re.S)
            unescaped = []
            for p in pushes:
                try:
                    unescaped.append(json.loads('"' + p + '"'))
                except Exception:
                    unescaped.append(p)
            joined = "\n".join(unescaped)
            hits = re.findall(r'\{[^{}]*"driveFileId"[^{}]*\}', joined)
            seen = set()
            for h in hits:
                try:
                    o = json.loads(h)
                    did = o.get("driveFileId")
                    if did and did not in seen:
                        seen.add(did)
                        cat = o.get("categorySlug") or "event-edits"
                        items.append({
                            "slug": o.get("slug"),
                            "title": o.get("title"),
                            "category_slug": cat,
                            "drive_file_id": did,
                            "aspect_ratio": o.get("aspectRatio") or "9:16",
                            "featured": bool(o.get("isBestOfWorks") or o.get("featured")),
                            "description": o.get("description") or "",
                            "tags": o.get("tags") or [],
                            "preview_url": f"https://rk-media-works.vercel.app/global/work?category={cat}",
                        })
                except Exception:
                    continue
            if items:
                source = "live_rk_media_works"
        except Exception:
            items = []
    if not items:
        items = load_portfolio_seed_items()
    res = upsert_portfolio_items(db, workspace_id, items)
    return {"source": source, "items_seen": len(items), **res}
