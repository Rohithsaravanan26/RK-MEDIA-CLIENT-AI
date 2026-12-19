from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.analytics_agent import generate_weekly_insights
from app.models import (
    Company,
    ConnectedAccount,
    CostLedger,
    OutreachLedger,
    PipelineDeal,
    PortfolioClickEvent,
    Thread,
)


def compute_funnel_and_overview(db: Session, workspace_id: str) -> dict[str, Any]:
    total_companies = int(db.execute(select(func.count(Company.id)).where(Company.workspace_id == workspace_id)).scalar_one())
    qualified = int(db.execute(select(func.count(Company.id)).where(Company.workspace_id == workspace_id, Company.latest_score >= 60)).scalar_one())
    already_reached = int(
        db.execute(
            select(func.count(Company.id)).where(
                Company.workspace_id == workspace_id,
                Company.outreach_status.in_(["ALREADY_REACHED", "IN_CONVERSATION", "COOLDOWN", "EXISTING_CLIENT"]),
            )
        ).scalar_one()
    )
    existing_clients = int(
        db.execute(
            select(func.count(Company.id)).where(Company.workspace_id == workspace_id, Company.outreach_status == "EXISTING_CLIENT")
        ).scalar_one()
    )
    replied = int(db.execute(select(func.count(Thread.id)).where(Thread.workspace_id == workspace_id, Thread.unread_count > 0)).scalar_one() or 0)
    positive = int(
        db.execute(
            select(func.count(Thread.id)).where(
                Thread.workspace_id == workspace_id,
                Thread.latest_classification.in_(["INTERESTED", "PRICING_REQUEST", "PORTFOLIO_REQUEST", "MEETING_REQUEST"]),
            )
        ).scalar_one()
    )
    portfolio_clicks = int(
        db.execute(select(func.count(PortfolioClickEvent.id)).where(PortfolioClickEvent.workspace_id == workspace_id)).scalar_one()
    )
    meetings = int(
        db.execute(select(func.count(PipelineDeal.id)).where(PipelineDeal.workspace_id == workspace_id, PipelineDeal.stage == "MEETING_BOOKED")).scalar_one()
    )
    won = int(
        db.execute(select(func.count(PipelineDeal.id)).where(PipelineDeal.workspace_id == workspace_id, PipelineDeal.stage == "WON")).scalar_one()
    )
    pipeline_value = float(
        db.execute(
            select(func.coalesce(func.sum(PipelineDeal.estimated_monthly_value_usd), 0.0)).where(
                PipelineDeal.workspace_id == workspace_id,
                PipelineDeal.stage.notin_(["LOST"]),
            )
        ).scalar_one()
    )
    total_spend = float(
        db.execute(select(func.coalesce(func.sum(CostLedger.estimated_usd), 0.0)).where(CostLedger.workspace_id == workspace_id)).scalar_one()
    )

    ch_rows = db.execute(
        select(OutreachLedger.channel, func.count(OutreachLedger.id))
        .where(OutreachLedger.workspace_id == workspace_id)
        .group_by(OutreachLedger.channel)
    ).all()
    channels = [{"channel": r[0], "count": int(r[1])} for r in ch_rows]

    country_rows = db.execute(
        select(Company.country_code, func.count(Company.id))
        .where(Company.workspace_id == workspace_id)
        .group_by(Company.country_code)
    ).all()
    countries = [{"country": r[0], "count": int(r[1])} for r in country_rows]

    ind_rows = db.execute(
        select(Company.primary_industry, func.count(Company.id))
        .where(Company.workspace_id == workspace_id)
        .group_by(Company.primary_industry)
    ).all()
    industries = [{"industry": r[0], "count": int(r[1])} for r in ind_rows]

    stage_rows = db.execute(
        select(PipelineDeal.stage, func.count(PipelineDeal.id), func.coalesce(func.sum(PipelineDeal.estimated_monthly_value_usd), 0.0))
        .where(PipelineDeal.workspace_id == workspace_id)
        .group_by(PipelineDeal.stage)
    ).all()
    stages = [{"stage": r[0], "count": int(r[1]), "value_usd": float(r[2])} for r in stage_rows]

    accts = db.execute(select(ConnectedAccount).where(ConnectedAccount.workspace_id == workspace_id)).scalars().all()
    deliverability = [
        {
            "provider": a.provider,
            "account": a.account_identifier,
            "status": a.status,
            "warmup_day": a.warmup_day,
            "bounce_rate_7d": a.bounce_rate_7d,
            "complaint_rate_7d": a.complaint_rate_7d,
        }
        for a in accts
    ]

    funnel = {
        "discovered": total_companies,
        "qualified": qualified,
        "reached": already_reached,
        "existing_clients": existing_clients,
        "portfolio_clicks": portfolio_clicks,
        "replied": replied,
        "positive": positive,
        "meetings": meetings,
        "won": won,
    }
    return {
        "funnel": funnel,
        "pipeline_value_usd": pipeline_value,
        "total_spend_usd": total_spend,
        "channels": channels,
        "countries": countries,
        "industries": industries,
        "stages": stages,
        "deliverability": deliverability,
        "insights": generate_weekly_insights(funnel, channels),
    }
