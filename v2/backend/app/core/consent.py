from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import AuditSessionLocal
from app.models.entities import ConsentToken, User

ALL_RECORD_TYPES = [
    "demographics",
    "allergies",
    "encounters",
    "prescriptions",
    "lab_results",
    "ocr_documents",
]


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def get_active_consent_for_user(
    patient_id: str,
    user: User,
    required_record_type: Optional[str] = None,
    allow_regulator: bool = True,
) -> Optional[ConsentToken]:
    """Queries the isolated Audit/Consent DB for an active ABDM-style consent covering required_record_type."""
    now = datetime.now(timezone.utc)
    with AuditSessionLocal() as adb:
        tokens = adb.execute(
            select(ConsentToken).where(
                ConsentToken.patient_id == patient_id,
                ConsentToken.status == "active",
            )
        ).scalars().all()

        for tok in tokens:
            if _as_utc(tok.expires_at) < now:
                tok.status = "expired"
                adb.commit()
                continue
            if tok.valid_from and _as_utc(tok.valid_from) > now:
                continue
            role_match = tok.granted_to_role == user.role
            user_match = tok.granted_to_user_id is None or tok.granted_to_user_id == user.id
            tenant_match = tok.granted_to_tenant_id is None or tok.granted_to_tenant_id == user.tenant_id
            if not (role_match and user_match and tenant_match):
                continue

            allowed = set(json.loads(tok.record_types_json or "[]"))
            revoked = set(json.loads(tok.revoked_record_types_json or "[]"))
            effective = allowed - revoked
            if required_record_type and required_record_type not in effective:
                continue
            return tok
    return None


def require_patient_consent(
    _db: Session,
    patient_id: str,
    user: User,
    required_record_type: Optional[str] = None,
    allow_regulator: bool = True,
) -> Optional[ConsentToken]:
    if user.role == "patient" and user.profile_id == patient_id:
        return None
    if allow_regulator and user.role == "regulator":
        return None
    tok = get_active_consent_for_user(patient_id, user, required_record_type=required_record_type)
    if not tok:
        rt_msg = f" for record type '{required_record_type}'" if required_record_type else ""
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"PDPA/ABDM Consent Gate: Active patient consent{rt_msg} is required.",
        )
    return tok


def find_active_consent(_db: Session, patient_id: str, user: User) -> Optional[ConsentToken]:
    return get_active_consent_for_user(patient_id, user)
