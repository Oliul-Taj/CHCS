from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.crypto import sign_qr_payload, verify_qr_payload
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.entities import ConsentToken, Patient, User
from app.schemas.dto import ConsentCreateRequest, ConsentRedeemRequest

router = APIRouter(prefix="/consents", tags=["PDPA 2026 Consent Management"])


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _serialize_consent(c: ConsentToken, *, is_owner_patient: bool) -> dict:
    item = {
        "id": c.id,
        "patient_id": c.patient_id,
        "granted_to_role": c.granted_to_role,
        "granted_to_user_id": c.granted_to_user_id,
        "granted_to_tenant_id": c.granted_to_tenant_id,
        "scope": c.scope,
        "purpose": c.purpose,
        "status": c.status,
        "expires_at": c.expires_at.isoformat() if c.expires_at else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }
    if is_owner_patient:
        item["otp_code"] = c.otp_code
        item["qr_token"] = c.qr_token
    return item


@router.get("")
def list_my_consents(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Lists consents visible to the current user.

    - Patients see all their own consents including OTP/QR to share.
    - Doctors and pharmacies only see ACTIVE consents granted to them (never pending OTPs).
    - Hospital admins only see ACTIVE consents scoped to their facility tenant.
    - Regulators see an audit list without OTP or QR credentials.
    """
    if user.role == "patient":
        if not user.profile_id:
            return {"consents": []}
        rows = db.execute(
            select(ConsentToken)
            .where(ConsentToken.patient_id == user.profile_id)
            .order_by(desc(ConsentToken.created_at))
        ).scalars().all()
        return {"consents": [_serialize_consent(c, is_owner_patient=True) for c in rows]}

    if user.role == "regulator":
        rows = db.execute(
            select(ConsentToken).order_by(desc(ConsentToken.created_at)).limit(50)
        ).scalars().all()
        return {"consents": [_serialize_consent(c, is_owner_patient=False) for c in rows]}

    if user.role == "hospital_admin":
        if not user.tenant_id:
            return {"consents": []}
        rows = db.execute(
            select(ConsentToken)
            .where(
                ConsentToken.status == "active",
                ConsentToken.granted_to_tenant_id == user.tenant_id,
            )
            .order_by(desc(ConsentToken.created_at))
            .limit(50)
        ).scalars().all()
        return {"consents": [_serialize_consent(c, is_owner_patient=False) for c in rows]}

    # Doctors and pharmacies: only active consents explicitly bound to this user (or their tenant)
    rows = db.execute(
        select(ConsentToken)
        .where(
            ConsentToken.granted_to_role == user.role,
            ConsentToken.status == "active",
            or_(
                ConsentToken.granted_to_user_id == user.id,
                (ConsentToken.granted_to_user_id.is_(None))
                & (ConsentToken.granted_to_tenant_id == user.tenant_id),
            ),
        )
        .order_by(desc(ConsentToken.created_at))
        .limit(50)
    ).scalars().all()
    return {"consents": [_serialize_consent(c, is_owner_patient=False) for c in rows]}


@router.post("", status_code=201)
def grant_consent(
    payload: ConsentCreateRequest,
    request: Request,
    user: User = Depends(require_roles(["patient"])),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, user.profile_id) if user.profile_id else None
    if not patient:
        raise HTTPException(status_code=404, detail="Patient profile not found")

    if payload.granted_to_role not in ("doctor", "hospital_admin", "pharmacy"):
        raise HTTPException(status_code=400, detail="Consent role must be doctor, hospital_admin, or pharmacy")

    otp = f"{secrets.randbelow(900000) + 100000}"
    expires = datetime.now(timezone.utc) + timedelta(hours=payload.duration_hours)
    qr = sign_qr_payload(
        {
            "kind": "consent",
            "patient_id": patient.id,
            "uhid": patient.uhid,
            "role": payload.granted_to_role,
            "otp": otp,
            "exp": int(expires.timestamp()),
        }
    )

    consent = ConsentToken(
        patient_id=patient.id,
        granted_to_role=payload.granted_to_role,
        granted_to_tenant_id=payload.granted_to_tenant_id,
        scope="clinical_read_write" if payload.granted_to_role in ("doctor", "hospital_admin") else "dispense_only",
        purpose=payload.purpose,
        otp_code=otp,
        qr_token=qr,
        status="pending",
        expires_at=expires,
    )
    db.add(consent)
    db.flush()

    record_audit_event(
        db,
        action="CONSENT_CREATED",
        resource_type="consent",
        resource_id=consent.id,
        actor_id=user.id,
        actor_role=user.role,
        ip_address=request.client.host if request.client else None,
        metadata={
            "patient_id": patient.id,
            "granted_to_role": payload.granted_to_role,
            "duration_hours": payload.duration_hours,
        },
    )
    db.commit()
    db.refresh(consent)

    return _serialize_consent(consent, is_owner_patient=True)


@router.post("/redeem")
def redeem_consent(
    payload: ConsentRedeemRequest,
    request: Request,
    user: User = Depends(require_roles(["doctor", "hospital_admin", "pharmacy"])),
    db: Session = Depends(get_db),
):
    """Activates a pending patient consent using the patient's 6-digit OTP or signed QR token."""
    now = datetime.now(timezone.utc)
    consent: ConsentToken | None = None

    if payload.qr_token:
        decoded = verify_qr_payload(payload.qr_token)
        if not decoded or decoded.get("kind") != "consent":
            raise HTTPException(status_code=400, detail="Invalid or expired consent QR token")
        if decoded.get("role") != user.role:
            raise HTTPException(status_code=403, detail="Consent token was not issued for your role")
        consent = db.execute(
            select(ConsentToken).where(
                ConsentToken.qr_token == payload.qr_token.strip(),
                ConsentToken.status == "pending",
            )
        ).scalar_one_or_none()
    elif payload.otp_code:
        stmt = select(ConsentToken).where(
            ConsentToken.otp_code == payload.otp_code.strip(),
            ConsentToken.granted_to_role == user.role,
            ConsentToken.status == "pending",
        )
        if payload.patient_id:
            stmt = stmt.where(ConsentToken.patient_id == payload.patient_id)
        consent = db.execute(stmt.order_by(desc(ConsentToken.created_at))).scalars().first()
    else:
        raise HTTPException(status_code=400, detail="Provide either otp_code or qr_token")

    if not consent:
        raise HTTPException(status_code=404, detail="Pending consent token not found or already used")
    if consent.expires_at and _as_utc(consent.expires_at) <= now:
        consent.status = "expired"
        db.commit()
        raise HTTPException(status_code=410, detail="Consent token has expired")
    if consent.granted_to_tenant_id and user.tenant_id and consent.granted_to_tenant_id != user.tenant_id:
        raise HTTPException(status_code=403, detail="Consent token is restricted to a different facility")

    consent.status = "active"
    consent.granted_to_user_id = user.id
    if not consent.granted_to_tenant_id:
        consent.granted_to_tenant_id = user.tenant_id

    record_audit_event(
        db,
        action="CONSENT_REDEEMED",
        resource_type="consent",
        resource_id=consent.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=user.tenant_id,
        ip_address=request.client.host if request.client else None,
        metadata={"patient_id": consent.patient_id},
    )
    db.commit()
    db.refresh(consent)
    return _serialize_consent(consent, is_owner_patient=False)


@router.post("/{consent_id}/revoke")
def revoke_consent(
    consent_id: str,
    request: Request,
    user: User = Depends(require_roles(["patient", "regulator"])),
    db: Session = Depends(get_db),
):
    consent = db.get(ConsentToken, consent_id)
    if not consent:
        raise HTTPException(status_code=404, detail="Consent token not found")
    if user.role == "patient" and consent.patient_id != user.profile_id:
        raise HTTPException(status_code=403, detail="Cannot revoke another patient's consent token")

    consent.status = "revoked"
    record_audit_event(
        db,
        action="CONSENT_REVOKED",
        resource_type="consent",
        resource_id=consent.id,
        actor_id=user.id,
        actor_role=user.role,
        ip_address=request.client.host if request.client else None,
        metadata={"patient_id": consent.patient_id},
    )
    db.commit()
    return {"id": consent.id, "status": "revoked"}
