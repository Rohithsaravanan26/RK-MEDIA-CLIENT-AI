from __future__ import annotations

import hashlib
import math
import re
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import PortfolioAsset

_DIM = get_settings().embedding_dim
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Niche synonym expansion improves free local vector matching dramatically
SYNONYMS = {
    "wedding": ["bridal", "vows", "couple", "pre-wedding", "floral", "ceremony", "reception"],
    "event": ["aftermovie", "concert", "festival", "gala", "summit", "stage", "live", "launch", "crowd"],
    "decor": ["decoration", "lighting", "stage", "floral", "venue", "design", "reveal"],
    "corporate": ["documentary", "conference", "summit", "brand", "keynote", "founder", "expo"],
    "av": ["lighting", "stage", "production", "sound", "live", "event-decorations-edits"],
    "experiential": ["promo", "motion", "ai", "activation", "launch", "content-creator-edits"],
    "catering": ["culinary", "food", "chef", "hospitality", "gala"],
    "real_estate": ["property", "villa", "architecture", "tour"],
}


def _expand(text: str) -> list[str]:
    toks = _TOKEN_RE.findall((text or "").lower())
    out = list(toks)
    for t in toks:
        if t in SYNONYMS:
            out.extend(SYNONYMS[t])
    return out


def embed_text(text: str, dim: int = _DIM) -> list[float]:
    """Produces a normalized embedding vector using fastembed if available, else zero-cost deterministic hash projection."""
    try:
        from fastembed import TextEmbedding  # type: ignore

        model = getattr(embed_text, "_model", None)
        if model is None:
            model = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
            setattr(embed_text, "_model", model)
        vec = list(next(model.embed([text])))
        if len(vec) == dim:
            return [float(x) for x in vec]
    except Exception:
        pass

    vec = [0.0] * dim
    tokens = _expand(text)
    if not tokens:
        return vec
    for tok in tokens:
        h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest()[:12], 16)
        idx = h % dim
        sign = 1.0 if ((h >> 1) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine_similarity(a: Iterable[float], b: Iterable[float]) -> float:
    va = list(a)
    vb = list(b)
    if not va or not vb or len(va) != len(vb):
        return 0.0
    dot = sum(x * y for x, y in zip(va, vb))
    na = math.sqrt(sum(x * x for x in va))
    nb = math.sqrt(sum(y * y for y in vb))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


INDUSTRY_TO_CATEGORY = {
    "Event Production": "event-edits",
    "AV & Live Events": "event-decorations-edits",
    "Event Design Studio": "event-decorations-edits",
    "Wedding Production": "wedding-decoration-edit",
    "Event Videography": "event-edits",
    "Corporate Event Agency": "documentary-style",
    "Experiential Marketing": "content-creator-edits",
}


def match_best_portfolio_asset(db: Session, workspace_id: str, industry: str, context_text: str = "") -> PortfolioAsset | None:
    assets = db.execute(
        select(PortfolioAsset).where(PortfolioAsset.workspace_id == workspace_id, PortfolioAsset.is_active.is_(True))
    ).scalars().all()
    if not assets:
        return None

    preferred_cat = INDUSTRY_TO_CATEGORY.get(industry, "event-edits")
    query_vec = embed_text(f"{industry} {preferred_cat} {context_text}")

    best: tuple[float, PortfolioAsset] | None = None
    for a in assets:
        vec = a.embedding if a.embedding else embed_text(f"{a.title} {a.category_slug} {a.description} {' '.join(a.tags_json or [])}")
        sim = cosine_similarity(query_vec, vec)
        # Category alignment + featured tie-breaker
        if a.category_slug == preferred_cat:
            sim += 0.35
        if a.featured:
            sim += 0.08
        if best is None or sim > best[0]:
            best = (sim, a)
    return best[1] if best else assets[0]
