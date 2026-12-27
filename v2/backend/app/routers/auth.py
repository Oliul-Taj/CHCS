from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.config import get_settings
from app.core.crypto import blind_index, decrypt_field, encrypt_field
from app.core.database import get_db
from app.core.rate_limit import rate_store
from app.core.security import (
    VALID_ROLES,
    create_access_token,
    create_refresh_token,
    decode_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.core.totp import generate_totp_secret, verify_totp
from app.models.entities import Patient, RefreshToken, User
from app.schemas.dto import LoginRequest, MFAConfirmRequest, RefreshRequest, RegisterRequest
from app.services.identity import resolve_identity

router = APIRouter(prefix="/auth", tags=["Authentication & RBAC"])


def _hash_refresh(tok: str) -> str:
    return hashlib.sha256(tok.encode("utf-8")).hexdigest()


@router.get("/sandbox-accounts")
def list_sandbox_accounts():
    """Returns sandbox demo credentials ONLY when CHCS_ENABLE_SANDBOX_DEMO=true in dev/test."""
    settings = get_settings()
    if not settings.ENABLE_SANDBOX_DEMO or not settings.is_local_dev_or_test:
        raise HTTPException(status_code=404, detail="Sandbox accounts disabled")
    return {
        "note": "Sandbox demo accounts for local evaluation only",
        "password_hint": "ChcsV2!2026",
        "accounts": [
            {"role": "patient", "email": "patient@chcs.bd", "name": "Mir Oliul Pasha Taj", "uhid": "BD-UHID-000101"},
            {"role": "doctor", "email": "doctor@chcs.bd", "name": "Dr. Sarah Jenkins (BMDC-10293)"},
            {"role": "hospital_admin", "email": "hospital@chcs.bd", "name": "Dhaka Medical Admin"},
            {"role": "pharmacy", "email": "pharmacy@chcs.bd", "name": "Lazz Pharma Dhaka"},
            {"role": "regulator", "email": "regulator@chcs.bd", "name": "DGHS / Regulator Officer"},
        ],
    }


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Must be one of {VALID_ROLES}")
    if payload.role != "patient":
        raise HTTPException(
            status_code=403,
            detail="Clinical, hospital, pharmacy, and regulator accounts require verified admin provisioning.",
        )

    existing = db.execute(select(User).where(User.email == payload.email.lower().strip())).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Email is already registered")

    raw_id = payload.identity_number or f"999{uuid.uuid4().int % 10**10:010d}"
    clean_id, id_type = resolve_identity(raw_id)
    if id_type == "unknown":
        clean_id, id_type = raw_id.strip(), (payload.identity_type or "nid")
    bidx = blind_index(clean_id)
    if db.execute(select(Patient).where(Patient.identity_bidx == bidx)).scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Identity number is already registered")

    uhid = f"BD-UHID-{uuid.uuid4().int % 900000 + 100000}"
    patient = Patient(
        uhid=uhid,
        full_name=payload.full_name.strip(),
        date_of_birth=payload.date_of_birth or "1995-01-01",
        gender=payload.gender or "unspecified",
        blood_group=payload.blood_group or "O+",
        division=payload.division or "Dhaka",
        district=payload.district or "Dhaka",
        identity_type=id_type,
        identity_number_enc=encrypt_field(clean_id) or "",
        identity_bidx=bidx or uuid.uuid4().hex,
        phone_enc=encrypt_field(payload.phone or "") or "",
        address_enc=encrypt_field(f"{payload.district}, {payload.division}, Bangladesh") or "",
    )
    db.add(patient)
    db.flush()

    user = User(
        email=payload.email.lower().strip(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role="patient",
        profile_id=patient.id,
        mfa_enabled=False,
    )
    db.add(user)
    db.flush()

    record_audit_event(
        db,
        action="USER_REGISTERED",
        resource_type="patient",
        resource_id=patient.id,
        actor_id=user.id,
        actor_role=user.role,
        ip_address=request.client.host if request.client else None,
        metadata={"uhid": uhid, "identity_type": id_type},
    )
    db.commit()

    access = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        full_name=user.full_name,
        profile_id=patient.id,
    )
    refresh, exp = create_refresh_token(user.id)
    db.add(RefreshToken(user_id=user.id, token_hash=_hash_refresh(refresh), expires_at=exp))
    db.commit()

    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "profile_id": patient.id,
            "uhid": uhid,
            "mfa_enabled": user.mfa_enabled,
        },
    }


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    norm_email = payload.email.lower().strip()
    retry_after = rate_store.get_lockout_remaining(norm_email)
    if retry_after > 0:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Account temporarily locked after repeated failed logins. Retry in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.execute(select(User).where(User.email == norm_email)).scalar_one_or_none()
    if not user or not verify_password(payload.password, user.password_hash):
        failures = rate_store.record_login_failure(norm_email)
        record_audit_event(
            db,
            action="LOGIN_FAILED",
            resource_type="auth",
            ip_address=request.client.host if request.client else None,
            metadata={"email": norm_email, "failure_count": failures},
            commit=True,
        )
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")

    if user.mfa_enabled:
        secret = decrypt_field(user.mfa_secret_enc) if user.mfa_secret_enc else None
        if not secret:
            raise HTTPException(status_code=500, detail="MFA is enabled but secret is not configured")
        if not payload.totp_code or not verify_totp(secret, payload.totp_code):
            rate_store.record_login_failure(norm_email)
            record_audit_event(
                db,
                action="LOGIN_MFA_FAILED",
                resource_type="auth",
                resource_id=user.id,
                actor_id=user.id,
                actor_role=user.role,
                ip_address=request.client.host if request.client else None,
                commit=True,
            )
            raise HTTPException(status_code=401, detail="Valid 6-digit MFA TOTP code is required")

    rate_store.clear_login_failures(norm_email)

    access = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        full_name=user.full_name,
        tenant_id=user.tenant_id,
        profile_id=user.profile_id,
    )
    refresh, exp = create_refresh_token(user.id)
    db.add(RefreshToken(user_id=user.id, token_hash=_hash_refresh(refresh), expires_at=exp))
    record_audit_event(
        db,
        action="LOGIN_SUCCESS",
        resource_type="auth",
        resource_id=user.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=user.tenant_id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    uhid = None
    if user.role == "patient" and user.profile_id:
        p = db.get(Patient, user.profile_id)
        uhid = p.uhid if p else None

    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "tenant_id": user.tenant_id,
            "profile_id": user.profile_id,
            "uhid": uhid,
            "mfa_enabled": user.mfa_enabled,
        },
    }


@router.post("/mfa/setup")
def setup_mfa(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Generates a new encrypted TOTP secret for the signed-in user (not active until confirmed)."""
    secret = generate_totp_secret()
    user.mfa_secret_enc = encrypt_field(secret)
    user.mfa_enabled = False
    db.commit()
    otpauth_uri = f"otpauth://totp/CHCS:{user.email}?secret={secret}&issuer=CHCS"
    return {"secret": secret, "otpauth_uri": otpauth_uri, "mfa_enabled": False}


@router.post("/mfa/confirm")
def confirm_mfa(
    payload: MFAConfirmRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    secret = decrypt_field(user.mfa_secret_enc) if user.mfa_secret_enc else None
    if not secret:
        raise HTTPException(status_code=400, detail="Run /auth/mfa/setup before confirming MFA")
    if not verify_totp(secret, payload.totp_code):
        raise HTTPException(status_code=400, detail="Invalid TOTP code")
    user.mfa_enabled = True
    record_audit_event(
        db,
        action="MFA_ENABLED",
        resource_type="auth",
        resource_id=user.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=user.tenant_id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"mfa_enabled": True}


@router.post("/refresh")
def refresh_token(payload: RefreshRequest, db: Session = Depends(get_db)):
    decoded = decode_token(payload.refresh_token)
    if decoded.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid refresh token type")

    th = _hash_refresh(payload.refresh_token)
    stored = db.execute(select(RefreshToken).where(RefreshToken.token_hash == th)).scalar_one_or_none()
    if not stored or stored.revoked:
        raise HTTPException(status_code=401, detail="Refresh token revoked or invalid")
    now = datetime.now(timezone.utc)
    exp_check = stored.expires_at
    if exp_check.tzinfo is None:
        exp_check = exp_check.replace(tzinfo=timezone.utc)
    if exp_check < now:
        raise HTTPException(status_code=401, detail="Refresh token expired")

    user = db.get(User, stored.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found")

    stored.revoked = True
    new_access = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        full_name=user.full_name,
        tenant_id=user.tenant_id,
        profile_id=user.profile_id,
    )
    new_refresh, new_exp = create_refresh_token(user.id)
    db.add(RefreshToken(user_id=user.id, token_hash=_hash_refresh(new_refresh), expires_at=new_exp))
    db.commit()

    return {"access_token": new_access, "refresh_token": new_refresh, "token_type": "bearer"}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uhid = None
    if user.role == "patient" and user.profile_id:
        p = db.get(Patient, user.profile_id)
        uhid = p.uhid if p else None
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "tenant_id": user.tenant_id,
        "profile_id": user.profile_id,
        "uhid": uhid,
        "mfa_enabled": user.mfa_enabled,
    }
