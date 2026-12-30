from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.consent import require_patient_consent
from app.core.crypto import encrypt_field, sign_qr_payload
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.entities import (
    Doctor,
    DrugCatalog,
    Encounter,
    ICD10Catalog,
    LabOrder,
    Patient,
    Prescription,
    PrescriptionItem,
    User,
)
from app.schemas.dto import EncounterCreateRequest, SafetyCheckRequest
from app.services.clinical_safety import check_prescription_safety

router = APIRouter(prefix="/clinical", tags=["Clinical Encounters & e-Prescription"])


@router.get("/drugs")
def search_drug_catalog(
    q: str = Query(default="", description="Search by DGDA brand name, generic name, DAR no, or manufacturer"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """Searches the full 41,738-medicine official DGDA Bangladesh registry with pagination (no hard catalog cap)."""
    stmt = select(DrugCatalog)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                DrugCatalog.brand_name.ilike(pat),
                DrugCatalog.generic_name.ilike(pat),
                DrugCatalog.dgda_code.ilike(pat),
                DrugCatalog.manufacturer.ilike(pat),
            )
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    rows = db.execute(stmt.order_by(DrugCatalog.brand_name).offset(offset).limit(limit)).scalars().all()
    return {
        "total": int(total),
        "offset": offset,
        "limit": limit,
        "drugs": [
            {
                "id": r.id,
                "dgda_code": r.dgda_code,
                "brand_name": r.brand_name,
                "generic_name": r.generic_name,
                "strength": r.strength,
                "dosage_form": r.dosage_form,
                "manufacturer": r.manufacturer,
                "drug_class": r.drug_class,
                "unit_price_bdt": r.unit_price_bdt,
            }
            for r in rows
        ],
    }


@router.get("/icd10")
def search_icd10(
    q: str = Query(default="", max_length=100),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    stmt = select(ICD10Catalog)
    if q.strip():
        pat = f"%{q.strip()}%"
        stmt = stmt.where(or_(ICD10Catalog.code.ilike(pat), ICD10Catalog.description.ilike(pat)))
    rows = db.execute(stmt.limit(25)).scalars().all()
    return {"codes": [{"code": r.code, "description": r.description, "category": r.category} for r in rows]}


@router.post("/safety-check")
def run_safety_check(
    payload: SafetyCheckRequest,
    user: User = Depends(require_roles(["doctor", "hospital_admin"])),
    db: Session = Depends(get_db),
):
    allergies: List[str] = []
    if payload.patient_id:
        p = db.get(Patient, payload.patient_id)
        if not p:
            raise HTTPException(status_code=404, detail="Patient not found")
        require_patient_consent(db, patient_id=p.id, user=user)
        allergies = json.loads(p.allergies_json or "[]")
    items_dicts = [it.model_dump() for it in payload.items]
    warnings = check_prescription_safety(allergies, items_dicts)
    return {"warnings": warnings, "allergies_checked": allergies}


@router.post("/encounters", status_code=201)
def create_encounter(
    payload: EncounterCreateRequest,
    request: Request,
    user: User = Depends(require_roles(["doctor"])),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, payload.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    require_patient_consent(db, patient_id=patient.id, user=user)

    doctor = db.get(Doctor, user.profile_id) if user.profile_id else None
    if not doctor:
        raise HTTPException(status_code=403, detail="Verified doctor profile is not linked to this account")

    allergies = json.loads(patient.allergies_json or "[]")
    rx_dicts = [it.model_dump() for it in payload.prescriptions]
    warnings = check_prescription_safety(allergies, rx_dicts)
    has_critical = any(str(w.get("severity", "")).upper() == "CRITICAL" for w in warnings)
    if has_critical and not payload.override_safety_warnings:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Critical allergy or drug-drug interaction detected. Review warnings or explicitly override.",
                "safety_warnings": warnings,
            },
        )

    enc = Encounter(
        tenant_id=doctor.tenant_id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        chief_complaint=payload.chief_complaint,
        soap_subjective_enc=encrypt_field(payload.soap_subjective) or "",
        soap_objective_enc=encrypt_field(payload.soap_objective) or "",
        soap_assessment_enc=encrypt_field(payload.soap_assessment) or "",
        soap_plan_enc=encrypt_field(payload.soap_plan) or "",
        icd10_code=payload.icd10_code,
        diagnosis_summary=payload.diagnosis_summary,
        vitals_json=json.dumps(payload.vitals),
    )
    db.add(enc)
    db.flush()

    created_rx = None
    if payload.prescriptions:
        rx_number = f"RX-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        valid_until = datetime.now(timezone.utc) + timedelta(days=30)
        qr_sig = sign_qr_payload(
            {
                "kind": "rx",
                "rx_number": rx_number,
                "patient_id": patient.id,
                "doctor_bmdc": doctor.bmdc_license,
                "exp": int(valid_until.timestamp()),
            }
        )
        rx = Prescription(
            rx_number=rx_number,
            tenant_id=doctor.tenant_id,
            encounter_id=enc.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            qr_signature=qr_sig,
            safety_warnings_json=json.dumps(warnings),
            status="active",
            valid_until=valid_until,
        )
        db.add(rx)
        db.flush()
        for it in payload.prescriptions:
            db.add(
                PrescriptionItem(
                    prescription_id=rx.id,
                    dgda_code=it.dgda_code,
                    generic_name=it.generic_name,
                    brand_name=it.brand_name,
                    strength=it.strength,
                    dosage_instruction=it.dosage_instruction,
                    duration_days=it.duration_days,
                    quantity_prescribed=it.quantity_prescribed,
                    unit_price_bdt=it.unit_price_bdt,
                )
            )
        created_rx = rx

    for lo in payload.lab_orders:
        db.add(
            LabOrder(
                tenant_id=doctor.tenant_id,
                encounter_id=enc.id,
                patient_id=patient.id,
                test_name=lo.test_name,
                loinc_code=lo.loinc_code,
                status="ordered",
            )
        )

    record_audit_event(
        db,
        action="ENCOUNTER_CREATED",
        resource_type="encounter",
        resource_id=enc.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=doctor.tenant_id,
        ip_address=request.client.host if request.client else None,
        metadata={
            "patient_id": patient.id,
            "icd10_code": payload.icd10_code,
            "rx_number": created_rx.rx_number if created_rx else None,
            "safety_warning_count": len(warnings),
            "override_safety_warnings": payload.override_safety_warnings,
        },
    )
    db.commit()

    return {
        "encounter_id": enc.id,
        "patient_id": patient.id,
        "safety_warnings": warnings,
        "prescription": (
            {
                "id": created_rx.id,
                "rx_number": created_rx.rx_number,
                "qr_signature": created_rx.qr_signature,
                "valid_until": created_rx.valid_until.isoformat(),
                "status": created_rx.status,
            }
            if created_rx
            else None
        ),
    }
