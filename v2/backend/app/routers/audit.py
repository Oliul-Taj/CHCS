from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select

from app.core.audit import verify_audit_chain
from app.core.crypto import key_ring_status
from app.core.database import AuditSessionLocal
from app.core.security import require_roles
from app.models.entities import AuditEvent, User

router = APIRouter(prefix="/audit", tags=["Immutable Hash-Chained Audit & Security"])


@router.get("/events")
def list_audit_events(
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(require_roles(["regulator", "hospital_admin"])),
):
    with AuditSessionLocal() as adb:
        rows = adb.execute(select(AuditEvent).order_by(desc(AuditEvent.seq)).limit(limit)).scalars().all()
    return {
        "events": [
            {
                "seq": r.seq,
                "timestamp_iso": r.timestamp_iso,
                "actor_id": r.actor_id,
                "actor_role": r.actor_role,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "metadata": json.loads(r.metadata_json or "{}"),
                "prev_hash": r.prev_hash,
                "event_hash": r.event_hash,
            }
            for r in rows
        ]
    }


@router.get("/verify")
def verify_chain(_user: User = Depends(require_roles(["regulator", "hospital_admin"]))):
    return verify_audit_chain()


@router.get("/key-rotation-status")
def get_key_rotation_status(_user: User = Depends(require_roles(["regulator", "hospital_admin"]))):
    return key_ring_status()
