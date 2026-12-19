from __future__ import annotations

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from app import db as db_module
from app.config import get_settings
from app.models import Campaign, CampaignStep, Company, ConnectedAccount, Contact, PipelineDeal
from app.seed import seed_initial_data
from app.services.discovery import run_discovery_job
from app.agents.research_agent import run_company_research
from app.agents.qualification_agent import qualify_company
from app.agents.personalisation_agent import generate_personalised_draft
from sqlalchemy import select


def _populate_isolated_test_fixtures(session, ws):
    """Test-only fixture data (never runs in production!)."""
    ws.execution_mode = "MOCK"
    session.add(
        ConnectedAccount(
            workspace_id=ws.id,
            provider="gmail",
            account_identifier="pytest@rkmediaworks.example",
            sending_domain="rkmediaworks.example",
            status="WARMING",
            daily_quota_limit=25,
            hourly_quota_limit=5,
            warmup_day=10,
        )
    )
    run_discovery_job(session, ws, countries=["US", "UK", "CA", "AU", "AE", "DE"], cities=[], industries=[], provider="mock", max_results=7, actor_id="pytest")
    demo_companies = session.execute(select(Company).where(Company.workspace_id == ws.id, Company.outreach_status == "NEVER_CONTACTED")).scalars().all()
    for comp in demo_companies:
        run_company_research(session, ws, comp)
        qualify_company(session, comp)
        contact = session.execute(select(Contact).where(Contact.company_id == comp.id)).scalars().first()
        generate_personalised_draft(session, ws, comp, contact, channel="EMAIL", step_number=1)
        session.add(PipelineDeal(workspace_id=ws.id, company_id=comp.id, primary_contact_id=contact.id if contact else None, title=f"{comp.display_name} — Reels", stage="QUALIFIED"))
    camp = Campaign(workspace_id=ws.id, name="Pytest Campaign", status="DRAFT", channel="EMAIL", target_countries_json=["US"], min_lead_score=50)
    session.add(camp)
    session.flush()
    session.add(CampaignStep(campaign_id=camp.id, step_number=1, delay_business_days=0, objective="INTRO"))
    session.commit()


@pytest.fixture(scope="function")
def test_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    url = f"sqlite:///{path}"
    db_module.reconfigure_engine(url)
    db_module.init_db()
    with db_module.SessionLocal() as session:
        ws = seed_initial_data(session)
        _populate_isolated_test_fixtures(session, ws)
        yield session, ws
    db_module.engine.dispose()
    try:
        os.remove(path)
    except OSError:
        pass


@pytest.fixture(scope="function")
def client(test_db):
    from app.main import create_app

    app = create_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="function")
def owner_headers(client):
    s = get_settings()
    r = client.post("/api/v1/auth/login", json={"email": s.owner_email, "password": s.owner_password})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
