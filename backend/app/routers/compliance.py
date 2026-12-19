from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit import verify_audit_chain
from app.db import get_db
from app.models import AuditLog, LIAssessment, SuppressionEntry, User
from app.schemas import LIACreateRequest, SuppressionCreateRequest
from app.security import get_current_user, require_roles
from app.services.compliance import add_suppression, erase_contact_dsr, load_policy_packs

router = APIRouter(prefix="/compliance", tags=["compliance"])


@router.get("/policies")
def list_policies(user: User = Depends(get_current_user)):
    return list(load_policy_packs().values())


@router.get("/suppressions")
def list_suppressions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(SuppressionEntry).where(SuppressionEntry.workspace_id == user.workspace_id).order_by(desc(SuppressionEntry.created_at)).limit(200)
    ).scalars().all()
    return [
        {
            "id": r.id,
            "scope": r.scope,
            "display_hint": r.display_hint,
            "hash_prefix": r.value_hash[:12],
            "reason": r.reason,
            "source": r.source,
            "permanent": r.permanent,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/suppressions")
def create_suppression(body: SuppressionCreateRequest, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    entry = add_suppression(db, user.workspace_id, scope=body.scope, raw_value=body.value, reason=body.reason, source="MANUAL")
    db.commit()
    return {"id": entry.id, "display_hint": entry.display_hint, "reason": entry.reason}


@router.get("/lia")
def list_lia(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(LIAssessment).where(LIAssessment.workspace_id == user.workspace_id).order_by(desc(LIAssessment.created_at))).scalars().all()
    return [
        {
            "id": r.id,
            "title": r.title,
            "country_codes": r.country_codes_json,
            "purpose": r.purpose,
            "safeguards": r.safeguards,
            "is_active": r.is_active,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.post("/lia")
def create_lia(body: LIACreateRequest, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    lia = LIAssessment(
        workspace_id=user.workspace_id,
        title=body.title,
        country_codes_json=body.country_codes,
        purpose=body.purpose,
        necessity_analysis=body.necessity_analysis,
        balancing_test=body.balancing_test,
        safeguards=body.safeguards,
        approved_by_user_id=user.id,
    )
    db.add(lia)
    db.commit()
    return {"id": lia.id, "title": lia.title}


@router.post("/dsr/erase/{contact_id}")
def dsr_erase(contact_id: str, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    try:
        res = erase_contact_dsr(db, user.workspace_id, contact_id, user.id)
        db.commit()
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/audit-logs")
def audit_logs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(AuditLog).where(AuditLog.workspace_id == user.workspace_id).order_by(desc(AuditLog.seq)).limit(100)
    ).scalars().all()
    ok, count, err = verify_audit_chain(db, user.workspace_id)
    return {
        "chain_valid": ok,
        "entries_checked": count,
        "chain_error": err,
        "logs": [
            {
                "seq": r.seq,
                "actor_type": r.actor_type,
                "action": r.action,
                "resource_type": r.resource_type,
                "policy_decision": r.policy_decision,
                "metadata": r.metadata_json,
                "entry_hash_prefix": r.entry_hash[:12],
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }
