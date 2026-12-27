from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.audit import verify_audit_chain
from app.core.database import get_db
from app.core.security import require_roles
from app.models.entities import AuditEvent, User

router = APIRouter(prefix="/audit", tags=["Immutable Audit Ledger (PDPA 2026)"])


@router.get("/events")
def list_audit_events(
    limit: int = Query(default=40, ge=1, le=200),
    _user: User = Depends(require_roles(["regulator", "hospital_admin"])),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(AuditEvent).order_by(desc(AuditEvent.seq)).limit(limit)).scalars().all()
    return {
        "events": [
            {
                "seq": ev.seq,
                "timestamp": ev.timestamp_iso,
                "actor_id": ev.actor_id,
                "actor_role": ev.actor_role,
                "action": ev.action,
                "resource_type": ev.resource_type,
                "resource_id": ev.resource_id,
                "metadata": json.loads(ev.metadata_json or "{}"),
                "prev_hash": ev.prev_hash[:16] + "...",
                "event_hash": ev.event_hash[:16] + "...",
            }
            for ev in rows
        ]
    }


@router.get("/verify")
def verify_chain(
    _user: User = Depends(require_roles(["regulator", "hospital_admin", "doctor"])),
    db: Session = Depends(get_db),
):
    return verify_audit_chain(db)
