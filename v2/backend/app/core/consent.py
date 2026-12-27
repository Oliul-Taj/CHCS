from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.entities import ConsentToken, User


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def find_active_consent(
    db: Session,
    *,
    patient_id: str,
    user: User,
) -> Optional[ConsentToken]:
    """Returns an active, non-expired, non-revoked consent granting user access to patient_id."""
    now = datetime.now(timezone.utc)
    candidates = db.execute(
        select(ConsentToken)
        .where(
            ConsentToken.patient_id == patient_id,
            ConsentToken.status == "active",
            ConsentToken.granted_to_role == user.role,
        )
        .order_by(desc(ConsentToken.created_at))
    ).scalars().all()

    for consent in candidates:
        if consent.expires_at and _as_utc(consent.expires_at) <= now:
            continue
        if consent.granted_to_user_id and consent.granted_to_user_id != user.id:
            continue
        if consent.granted_to_tenant_id and consent.granted_to_tenant_id != user.tenant_id:
            continue
        return consent

    return None


def require_patient_consent(
    db: Session,
    *,
    patient_id: str,
    user: User,
    allow_regulator: bool = False,
) -> Optional[ConsentToken]:
    """Enforces patient consent before clinical or admin access to PHI.

    - Patients can always access their own record (and never another patient's).
    - Doctors and hospital admins MUST hold an active, non-expired, non-revoked consent.
    - Regulators are only permitted when allow_regulator=True (statutory oversight).
    """
    if user.role == "patient":
        if user.profile_id != patient_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Patients may only access their own records",
            )
        return None

    if user.role == "regulator":
        if allow_regulator:
            return None
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Regulator role is not permitted on this clinical patient record endpoint",
        )

    consent = find_active_consent(db, patient_id=patient_id, user=user)
    if consent is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Active patient consent is required to access this patient's records. Redeem a patient OTP or QR consent token first.",
        )
    return consent
