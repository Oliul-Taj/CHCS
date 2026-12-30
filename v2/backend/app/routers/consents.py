from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.consent import ALL_RECORD_TYPES
from app.core.crypto import hash_otp, sign_qr_payload, verify_otp_hash, verify_qr_payload
from app.core.database import AuditSessionLocal, get_db
from app.core.security import get_current_user, require_roles
from app.models.entities import ConsentToken, Patient, User

router = APIRouter(prefix="/consents", tags=["PDPA & ABDM Granular Consent"])


class ConsentCreateV21(BaseModel):
    granted_to_role: str = Field(default="doctor")
    granted_to_tenant_id: Optional[str] = None
    scope: str = Field(default="clinical_read_write")
    record_types: List[str] = Field(default_factory=lambda: list(ALL_RECORD_TYPES))
    purpose: str = Field(default="Outpatient consultation")
    expires_in_minutes: Optional[int] = Field(default=None, ge=5, le=43200)
    duration_hours: Optional[int] = Field(default=None, ge=1, le=720)  # legacy v2.0 field
    sms_fallback_enabled: bool = Field(default=True)


class ConsentRedeemV21(BaseModel):
    patient_id: Optional[str] = None
    otp_code: Optional[str] = None
    qr_token: Optional[str] = None


class ConsentRevokeV21(BaseModel):
    record_types: Optional[List[str]] = None  # If omitted, revokes entire consent token


def _serialize_consent(c: ConsentToken, plaintext_otp: Optional[str] = None, *, include_credentials: bool = True) -> dict:
    allowed = json.loads(c.record_types_json or "[]")
    revoked = json.loads(c.revoked_record_types_json or "[]")
    effective = [rt for rt in allowed if rt not in revoked]
    sms_text = (
        f"CHCS OTP: {plaintext_otp} | Valid until {c.expires_at.strftime('%H:%M UTC')} | "
        f"Records: {','.join(effective[:3])} | Reply STOP to revoke."
        if (plaintext_otp and c.sms_fallback_enabled)
        else None
    )
    item = {
        "id": c.id,
        "patient_id": c.patient_id,
        "granted_to_role": c.granted_to_role,
        "granted_to_user_id": c.granted_to_user_id,
        "granted_to_tenant_id": c.granted_to_tenant_id,
        "scope": c.scope,
        "record_types": allowed,
        "revoked_record_types": revoked,
        "effective_record_types": effective,
        "purpose": c.purpose,
        "sms_fallback_text": sms_text,
        "status": c.status,
        "valid_from": c.valid_from.isoformat() if c.valid_from else None,
        "expires_at": c.expires_at.isoformat() if c.expires_at else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }
    if include_credentials:
        # OTP is stored only as an HMAC hash; the plaintext is returned once, at creation.
        item["otp_code"] = plaintext_otp
        item["otp_stored_as"] = "HMAC-SHA256 hash (no plaintext in DB)"
        item["qr_token"] = c.qr_token
    return item


def _expiry_minutes(payload: ConsentCreateV21) -> int:
    if payload.expires_in_minutes is not None:
        return payload.expires_in_minutes
    if payload.duration_hours is not None:
        return payload.duration_hours * 60
    return 60


@router.get("")
def list_my_consents(user: User = Depends(get_current_user)):
    """Lists consents visible to the current user.

    - Patients see all their own consents (including the QR token to share).
    - Doctors and pharmacies see only ACTIVE consents granted to their role and bound to them or their facility.
    - Hospital admins see only ACTIVE consents scoped to their facility.
    - Regulators see an audit list without OTP or QR credentials.
    Pending consents (OTP not yet redeemed) are never shown to non-patient roles.
    """
    is_patient = user.role == "patient"
    with AuditSessionLocal() as adb:
        stmt = select(ConsentToken).order_by(desc(ConsentToken.created_at))
        if is_patient:
            if not user.profile_id:
                return {"consents": [], "available_record_types": ALL_RECORD_TYPES}
            stmt = stmt.where(ConsentToken.patient_id == user.profile_id)
        elif user.role == "regulator":
            pass
        elif user.role == "hospital_admin":
            stmt = stmt.where(ConsentToken.status == "active", ConsentToken.granted_to_tenant_id == user.tenant_id)
        else:
            stmt = stmt.where(
                ConsentToken.granted_to_role == user.role,
                ConsentToken.status == "active",
                or_(
                    ConsentToken.granted_to_user_id == user.id,
                    (ConsentToken.granted_to_user_id.is_(None))
                    & (ConsentToken.granted_to_tenant_id == user.tenant_id),
                ),
            )
        rows = adb.execute(stmt.limit(50)).scalars().all()
    return {
        "consents": [_serialize_consent(c, include_credentials=is_patient) for c in rows],
        "available_record_types": ALL_RECORD_TYPES,
    }


@router.post("", status_code=201)
def grant_consent(
    payload: ConsentCreateV21,
    request: Request,
    user: User = Depends(require_roles(["patient"])),
    db: Session = Depends(get_db),
):
    if not user.profile_id:
        raise HTTPException(status_code=400, detail="Patient profile not linked")
    patient = db.get(Patient, user.profile_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient record not found")

    valid_types = [rt for rt in payload.record_types if rt in ALL_RECORD_TYPES] or list(ALL_RECORD_TYPES)
    now = datetime.now(timezone.utc)
    expires_minutes = _expiry_minutes(payload)
    expires_at = now + timedelta(minutes=expires_minutes)
    otp = f"{secrets.randbelow(900000) + 100000}"

    qr_token = sign_qr_payload({
        "type": "CONSENT",
        "patient_id": patient.id,
        "uhid": patient.uhid,
        "role": payload.granted_to_role,
        "record_types": valid_types,
        "exp": expires_at.timestamp(),
    })

    with AuditSessionLocal() as adb:
        tok = ConsentToken(
            patient_id=patient.id,
            granted_to_role=payload.granted_to_role,
            granted_to_tenant_id=payload.granted_to_tenant_id,
            scope=payload.scope,
            record_types_json=json.dumps(valid_types),
            revoked_record_types_json="[]",
            purpose=payload.purpose,
            otp_hash=hash_otp(otp, patient.id),
            qr_token=qr_token,
            sms_fallback_enabled=payload.sms_fallback_enabled,
            status="pending",  # becomes active only after the doctor/pharmacy redeems the OTP or QR
            valid_from=now,
            expires_at=expires_at,
        )
        adb.add(tok)
        adb.commit()
        adb.refresh(tok)

    record_audit_event(
        db,
        action="ABDM_CONSENT_GRANTED",
        resource_type="consent_token",
        resource_id=tok.id,
        actor_id=user.id,
        actor_role=user.role,
        ip_address=request.client.host if request.client else None,
        metadata={"record_types": valid_types, "expires_in_minutes": expires_minutes},
    )
    return _serialize_consent(tok, plaintext_otp=otp)


@router.post("/redeem")
def redeem_consent(
    payload: ConsentRedeemV21,
    user: User = Depends(require_roles(["doctor", "hospital_admin", "pharmacy"])),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    tok = None
    with AuditSessionLocal() as adb:
        if payload.qr_token:
            decoded = verify_qr_payload(payload.qr_token)
            if not decoded or decoded.get("type") != "CONSENT":
                raise HTTPException(status_code=400, detail="Invalid or expired QR consent token")
            if decoded.get("role") and decoded.get("role") != user.role:
                raise HTTPException(status_code=403, detail="Consent token was not issued for your role")
            tok = adb.execute(
                select(ConsentToken).where(
                    ConsentToken.qr_token == payload.qr_token,
                    ConsentToken.status == "pending",
                )
            ).scalar_one_or_none()
        elif payload.otp_code:
            stmt = select(ConsentToken).where(
                ConsentToken.status == "pending",
                ConsentToken.granted_to_role == user.role,
            )
            if payload.patient_id:
                stmt = stmt.where(ConsentToken.patient_id == payload.patient_id)
            pending_tokens = adb.execute(stmt.order_by(desc(ConsentToken.created_at))).scalars().all()
            for candidate in pending_tokens:
                if verify_otp_hash(payload.otp_code, candidate.otp_hash, candidate.patient_id):
                    tok = candidate
                    break
        else:
            raise HTTPException(status_code=400, detail="Provide otp_code or qr_token")

        if not tok:
            raise HTTPException(status_code=404, detail="Pending consent token not found or already used")
        if tok.granted_to_tenant_id and user.tenant_id and tok.granted_to_tenant_id != user.tenant_id:
            raise HTTPException(status_code=403, detail="Consent token is restricted to a different facility")
        exp = tok.expires_at if tok.expires_at.tzinfo else tok.expires_at.replace(tzinfo=timezone.utc)
        if exp < now:
            tok.status = "expired"
            adb.commit()
            raise HTTPException(status_code=410, detail="Consent token has expired")
        tok.status = "active"
        tok.granted_to_user_id = user.id
        if not tok.granted_to_tenant_id:
            tok.granted_to_tenant_id = user.tenant_id
        adb.commit()
        adb.refresh(tok)

    patient = db.get(Patient, tok.patient_id)
    record_audit_event(
        db,
        action="ABDM_CONSENT_REDEEMED",
        resource_type="consent_token",
        resource_id=tok.id,
        actor_id=user.id,
        actor_role=user.role,
        metadata={"patient_id": tok.patient_id},
    )
    result = _serialize_consent(tok, include_credentials=False)
    result["consent"] = _serialize_consent(tok, include_credentials=False)
    result["patient"] = (
        {"id": patient.id, "uhid": patient.uhid, "full_name": patient.full_name} if patient else None
    )
    return result


@router.post("/{consent_id}/revoke")
def revoke_consent(
    consent_id: str,
    payload: Optional[ConsentRevokeV21] = None,
    user: User = Depends(require_roles(["patient", "regulator"])),
    db: Session = Depends(get_db),
):
    with AuditSessionLocal() as adb:
        tok = adb.get(ConsentToken, consent_id)
        if not tok:
            raise HTTPException(status_code=404, detail="Consent token not found")
        if user.role == "patient" and tok.patient_id != user.profile_id:
            raise HTTPException(status_code=403, detail="Cannot revoke another patient's consent")

        if payload and payload.record_types:
            rev = set(json.loads(tok.revoked_record_types_json or "[]"))
            rev.update(payload.record_types)
            tok.revoked_record_types_json = json.dumps(sorted(rev))
            allowed = set(json.loads(tok.record_types_json or "[]"))
            if allowed.issubset(rev):
                tok.status = "revoked"
        else:
            tok.status = "revoked"
        adb.commit()
        adb.refresh(tok)

    record_audit_event(
        db,
        action="ABDM_CONSENT_REVOKED",
        resource_type="consent_token",
        resource_id=tok.id,
        actor_id=user.id,
        actor_role=user.role,
        metadata={"partial_record_types": payload.record_types if payload else None},
    )
    return _serialize_consent(tok)
