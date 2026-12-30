from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import AuditSessionLocal
from app.models.entities import AuditEvent

GENESIS_HASH = "0" * 64


def _compute_hash(
    seq: int,
    timestamp_iso: str,
    tenant_id: Optional[str],
    actor_id: Optional[str],
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    metadata_json: str,
    prev_hash: str,
) -> str:
    payload = "|".join([
        str(seq), timestamp_iso, tenant_id or "", actor_id or "",
        action, resource_type, resource_id or "", metadata_json, prev_hash,
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def record_audit_event(
    _db_ignored: Optional[Session],
    *,
    action: str,
    resource_type: str,
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
    tenant_id: Optional[str] = None,
    resource_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    commit: bool = True,
) -> AuditEvent:
    """Appends a tamper-evident hash-chained event to the isolated Audit DB."""
    with AuditSessionLocal() as adb:
        last = adb.execute(select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(1)).scalar_one_or_none()
        next_seq = (last.seq + 1) if last else 1
        prev_hash = last.event_hash if last else GENESIS_HASH
        ts = datetime.now(timezone.utc).isoformat()
        meta_json = json.dumps(metadata or {}, sort_keys=True, separators=(",", ":"))
        event_hash = _compute_hash(
            next_seq, ts, tenant_id, actor_id, action, resource_type, resource_id, meta_json, prev_hash
        )
        ev = AuditEvent(
            seq=next_seq,
            timestamp_iso=ts,
            tenant_id=tenant_id,
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            metadata_json=meta_json,
            prev_hash=prev_hash,
            event_hash=event_hash,
        )
        adb.add(ev)
        adb.commit()
        adb.refresh(ev)
        return ev


def verify_audit_chain(_db_ignored: Optional[Session] = None) -> Dict[str, Any]:
    with AuditSessionLocal() as adb:
        events = adb.execute(select(AuditEvent).order_by(AuditEvent.seq.asc())).scalars().all()
        prev = GENESIS_HASH
        for ev in events:
            expected = _compute_hash(
                ev.seq, ev.timestamp_iso, ev.tenant_id, ev.actor_id,
                ev.action, ev.resource_type, ev.resource_id, ev.metadata_json, prev
            )
            if ev.prev_hash != prev or ev.event_hash != expected:
                return {"valid": False, "checked": len(events), "checked_events": len(events), "broken_at_seq": ev.seq}
            prev = ev.event_hash
        return {"valid": True, "checked": len(events), "checked_events": len(events), "latest_hash": prev}
