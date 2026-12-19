from __future__ import annotations

from sqlalchemy import select

from app.models import Company, PortfolioAsset
from app.services.discovery import run_discovery_job
from app.services.embeddings import match_best_portfolio_asset
from app.services.outreach_ledger import import_already_reached_csv, is_company_blocked_from_outreach, mark_company_reached


def test_seed_contains_all_63_portfolio_assets_and_blocks_existing_clients(test_db):
    db, ws = test_db
    assets = db.execute(select(PortfolioAsset).where(PortfolioAsset.workspace_id == ws.id)).scalars().all()
    assert len(assets) == 63

    phemstar = db.execute(select(Company).where(Company.display_name == "Phemstar Event Productions")).scalar_one()
    blocked, reason = is_company_blocked_from_outreach(phemstar)
    assert blocked and "existing client" in reason.lower()

    best_wed = match_best_portfolio_asset(db, ws.id, "Wedding Production", "floral decor reveal")
    assert best_wed is not None and "wedding" in best_wed.category_slug


def test_discovery_deduplicates_and_tracks_already_reached(test_db):
    db, ws = test_db
    # Running mock discovery again should dedupe all 7 already-seeded companies
    job = run_discovery_job(db, ws, countries=["US", "UK", "CA", "AU", "AE", "DE"], cities=[], industries=[], provider="mock", max_results=7)
    assert job.items_created == 0 and job.items_deduped == 7


def test_cross_channel_outreach_ledger_blocks_repeat(test_db):
    db, ws = test_db
    comp = db.execute(select(Company).where(Company.outreach_status == "NEVER_CONTACTED")).scalars().first()
    mark_company_reached(db, workspace_id=ws.id, company=comp, channel="INSTAGRAM_ASSISTED", source="ASSISTED_QUEUE", cooldown_days=90)
    assert comp.outreach_status == "ALREADY_REACHED"
    assert comp.touch_count == 1
    blocked, reason = is_company_blocked_from_outreach(comp)
    assert blocked and "INSTAGRAM_ASSISTED" in reason


def test_already_reached_csv_importer(test_db):
    db, ws = test_db
    csv_text = "company_name,domain,instagram,channel,status,notes\nPast Agency One,pastagency.example,pastagencyig,WHATSAPP_ASSISTED,ALREADY_REACHED,DMd last month\nVIP Client Two,vipclient.example,,MANUAL_IMPORT,EXISTING_CLIENT,Active client\n"
    res = import_already_reached_csv(db, ws.id, csv_text)
    assert res["created"] == 2
    vip = db.execute(select(Company).where(Company.canonical_domain == "vipclient.example")).scalar_one()
    assert vip.outreach_status == "EXISTING_CLIENT"
