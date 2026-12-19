from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import record_audit
from app.db import get_db
from app.models import User, Workspace
from app.schemas import ExecutionModeRequest, KillSwitchRequest, LoginRequest, RefreshRequest
from app.security import create_token, decode_token, get_current_user, require_roles, verify_password
from app.services.realtime import publish_event

router = APIRouter(tags=["auth-system"])


@router.post("/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email == body.email.strip().lower())).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    user.last_login_at = datetime.now(timezone.utc)
    record_audit(db, workspace_id=user.workspace_id, actor_type="USER", actor_id=user.id, action="USER_LOGIN", resource_type="user", resource_id=user.id)
    db.commit()
    return {
        "access_token": create_token(user.id, user.workspace_id, user.role, "access"),
        "refresh_token": create_token(user.id, user.workspace_id, user.role, "refresh"),
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role, "workspace_id": user.workspace_id},
    }


@router.post("/auth/refresh")
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    data = decode_token(body.refresh_token, expected_type="refresh")
    user = db.get(User, data["sub"])
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid refresh user")
    return {
        "access_token": create_token(user.id, user.workspace_id, user.role, "access"),
        "user": {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role},
    }


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role, "workspace_id": user.workspace_id}


@router.get("/system/status")
def system_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    return {
        "workspace_name": ws.name if ws else "RK Media Works",
        "execution_mode": ws.execution_mode if ws else "MOCK",
        "global_paused": ws.global_paused if ws else False,
        "daily_api_budget_usd": ws.daily_api_budget_usd if ws else 0.0,
        "default_price_usd": ws.default_price_usd if ws else 90.0,
    }


@router.post("/system/kill-switch")
def kill_switch(body: KillSwitchRequest, user: User = Depends(require_roles("OWNER", "ADMIN")), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    ws.global_paused = body.paused
    record_audit(
        db,
        workspace_id=ws.id,
        actor_type="USER",
        actor_id=user.id,
        action="KILL_SWITCH_TOGGLED",
        resource_type="workspace",
        resource_id=ws.id,
        policy_decision="PAUSED" if body.paused else "RESUMED",
        metadata={"reason": body.reason},
    )
    db.commit()
    publish_event(ws.id, "system.status", {"global_paused": ws.global_paused, "execution_mode": ws.execution_mode})
    return {"global_paused": ws.global_paused, "reason": body.reason}


@router.post("/system/execution-mode")
def set_execution_mode(body: ExecutionModeRequest, user: User = Depends(require_roles("OWNER")), db: Session = Depends(get_db)):
    ws = db.get(Workspace, user.workspace_id)
    old = ws.execution_mode
    ws.execution_mode = body.mode
    record_audit(
        db,
        workspace_id=ws.id,
        actor_type="USER",
        actor_id=user.id,
        action="EXECUTION_MODE_CHANGED",
        resource_type="workspace",
        resource_id=ws.id,
        metadata={"from": old, "to": body.mode},
    )
    db.commit()
    publish_event(ws.id, "system.status", {"global_paused": ws.global_paused, "execution_mode": ws.execution_mode})
    return {"execution_mode": ws.execution_mode}
