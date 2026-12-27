from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

GENESIS_HASH = "0" * 64


def _compute_hash(
    prev_hash: str,
    timestamp_iso: str,
    actor_id: Optional[str],
    actor_role: Optional[str],
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    payload_json: str,
) -> str:
    body = "|".join(
        [
            prev_hash,
            timestamp_iso,
            actor_id or "",
            actor_role or "",
            action,
            resource_type,
            resource_id or "",
            payload_json,
        ]
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def record_audit_event(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
    tenant_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    commit: bool = False,
):
    """Appends an immutable, SHA-256 hash-chained audit record (PDPA 2026)."""
    from app.models.entities import AuditEvent

    last = db.execute(select(AuditEvent).order_by(desc(AuditEvent.seq))).scalars().first()
    prev_hash = last.event_hash if last else GENESIS_HASH
    next_seq = (last.seq + 1) if last else 1

    now_iso = datetime.now(timezone.utc).isoformat()
    payload_json = json.dumps(metadata or {}, sort_keys=True, separators=(",", ":"))
    event_hash = _compute_hash(
        prev_hash, now_iso, actor_id, actor_role, action, resource_type, resource_id, payload_json
    )

    ev = AuditEvent(
        seq=next_seq,
        timestamp_iso=now_iso,
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        metadata_json=payload_json,
        prev_hash=prev_hash,
        event_hash=event_hash,
    )
    db.add(ev)
    if commit:
        db.commit()
        db.refresh(ev)
    return ev


def verify_audit_chain(db: Session) -> Dict[str, Any]:
    """Cryptographically verifies the entire append-only audit hash chain."""
    from app.models.entities import AuditEvent

    events = db.execute(select(AuditEvent).order_by(AuditEvent.seq.asc())).scalars().all()
    prev_hash = GENESIS_HASH
    for ev in events:
        if ev.prev_hash != prev_hash:
            return {
                "valid": False,
                "checked_events": ev.seq - 1,
                "broken_at_seq": ev.seq,
                "reason": "prev_hash mismatch",
            }
        expected = _compute_hash(
            ev.prev_hash,
            ev.timestamp_iso,
            ev.actor_id,
            ev.actor_role,
            ev.action,
            ev.resource_type,
            ev.resource_id,
            ev.metadata_json,
        )
        if ev.event_hash != expected:
            return {
                "valid": False,
                "checked_events": ev.seq - 1,
                "broken_at_seq": ev.seq,
                "reason": "event_hash tamper detected",
            }
        prev_hash = ev.event_hash

    return {
        "valid": True,
        "checked_events": len(events),
        "head_hash": prev_hash,
        "broken_at_seq": None,
        "reason": None,
    }
