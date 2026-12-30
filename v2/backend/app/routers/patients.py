from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.consent import find_active_consent, require_patient_consent
from app.core.crypto import blind_index, decrypt_field, mask_sensitive
from app.core.database import get_db
from app.core.security import require_roles
from app.models.entities import Doctor, Encounter, LabOrder, OCRDocument, Patient, Prescription, User
from app.schemas.dto import PatientAllergyUpdate
from app.services.identity import resolve_identity

router = APIRouter(prefix="/patients", tags=["Patients & Longitudinal EHR"])


def _serialize_patient(
    p: Patient,
    *,
    include_pii: bool = False,
    include_clinical_summary: bool = True,
    has_consent: bool | None = None,
) -> dict:
    raw_id = decrypt_field(p.identity_number_enc) or ""
    raw_phone = decrypt_field(p.phone_enc) or ""
    raw_addr = decrypt_field(p.address_enc) or ""
    data = {
        "id": p.id,
        "uhid": p.uhid,
        "full_name": p.full_name,
        "date_of_birth": p.date_of_birth,
        "gender": p.gender,
        "blood_group": p.blood_group,
        "division": p.division,
        "district": p.district,
        "identity_type": p.identity_type,
        "identity_display": raw_id if include_pii else mask_sensitive(raw_id, 4),
        "phone": raw_phone if include_pii else mask_sensitive(raw_phone, 4),
        "address": raw_addr if include_pii else f"{p.district}, {p.division}",
        "allergies": json.loads(p.allergies_json or "[]") if include_clinical_summary else [],
        "chronic_conditions": json.loads(p.chronic_conditions_json or "[]") if include_clinical_summary else [],
        "encrypted_at_rest": p.identity_number_enc.startswith(("v2:", "v1:", "v2gcm:")),
    }
    if has_consent is not None:
        data["has_active_consent"] = has_consent
    return data


@router.get("/me")
def get_my_profile(
    request: Request,
    user: User = Depends(require_roles(["patient"])),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, user.profile_id) if user.profile_id else None
    if not patient:
        raise HTTPException(status_code=404, detail="Patient record not linked")
    record_audit_event(
        db,
        action="PATIENT_SELF_READ",
        resource_type="patient",
        resource_id=patient.id,
        actor_id=user.id,
        actor_role=user.role,
        ip_address=request.client.host if request.client else None,
        commit=True,
    )
    return _serialize_patient(patient, include_pii=True)


@router.get("/search")
def search_patients(
    q: str = Query(..., min_length=1),
    user: User = Depends(require_roles(["doctor", "hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    clean, id_type = resolve_identity(q)
    results = []
    if id_type == "uhid":
        p = db.execute(select(Patient).where(Patient.uhid == clean)).scalar_one_or_none()
        if p:
            results = [p]
    elif id_type in ("nid", "bc", "passport"):
        p = db.execute(select(Patient).where(Patient.identity_bidx == blind_index(clean))).scalar_one_or_none()
        if p:
            results = [p]
    if not results:
        results = db.execute(
            select(Patient).where((Patient.full_name_bidx == blind_index(q.strip())) | (Patient.uhid.ilike(f"%{q.strip()}%"))).limit(15)
        ).scalars().all()

    serialized = []
    for p in results:
        consented = user.role == "regulator" or (find_active_consent(db, patient_id=p.id, user=user) is not None)
        serialized.append(
            _serialize_patient(
                p,
                include_pii=False,
                include_clinical_summary=consented,
                has_consent=consented,
            )
        )
    return {"patients": serialized}


@router.get("/{patient_id}/timeline")
def get_patient_timeline(
    patient_id: str,
    request: Request,
    user: User = Depends(require_roles(["patient", "doctor", "hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    require_patient_consent(db, patient_id=patient.id, user=user, allow_regulator=True)

    encounters = db.execute(
        select(Encounter).where(Encounter.patient_id == patient_id).order_by(desc(Encounter.created_at))
    ).scalars().all()
    prescriptions = db.execute(
        select(Prescription).where(Prescription.patient_id == patient_id).order_by(desc(Prescription.created_at))
    ).scalars().all()
    labs = db.execute(
        select(LabOrder).where(LabOrder.patient_id == patient_id).order_by(desc(LabOrder.created_at))
    ).scalars().all()
    ocr_docs = db.execute(
        select(OCRDocument).where(OCRDocument.patient_id == patient_id).order_by(desc(OCRDocument.created_at))
    ).scalars().all()

    doc_map = {d.id: f"{d.full_name} ({d.specialty})" for d in db.execute(select(Doctor)).scalars().all()}

    record_audit_event(
        db,
        action="TIMELINE_VIEWED",
        resource_type="patient",
        resource_id=patient.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=user.tenant_id,
        ip_address=request.client.host if request.client else None,
        metadata={"encounters_count": len(encounters)},
        commit=True,
    )

    return {
        "patient": _serialize_patient(patient, include_pii=(user.role == "patient"), has_consent=True),
        "encounters": [
            {
                "id": e.id,
                "doctor": doc_map.get(e.doctor_id, "Clinician"),
                "chief_complaint": e.chief_complaint,
                "icd10_code": e.icd10_code,
                "diagnosis_summary": e.diagnosis_summary,
                "soap_subjective": decrypt_field(e.soap_subjective_enc),
                "soap_objective": decrypt_field(e.soap_objective_enc),
                "soap_assessment": decrypt_field(e.soap_assessment_enc),
                "soap_plan": decrypt_field(e.soap_plan_enc),
                "vitals": json.loads(e.vitals_json or "{}"),
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in encounters
        ],
        "prescriptions": [
            {
                "id": rx.id,
                "rx_number": rx.rx_number,
                "doctor": doc_map.get(rx.doctor_id, "Clinician"),
                "status": rx.status,
                "qr_signature": rx.qr_signature,
                "safety_warnings": json.loads(rx.safety_warnings_json or "[]"),
                "valid_until": rx.valid_until.isoformat() if rx.valid_until else None,
                "created_at": rx.created_at.isoformat() if rx.created_at else None,
                "items": [
                    {
                        "id": it.id,
                        "generic_name": it.generic_name,
                        "brand_name": it.brand_name,
                        "strength": it.strength,
                        "dosage_instruction": it.dosage_instruction,
                        "duration_days": it.duration_days,
                        "quantity_prescribed": it.quantity_prescribed,
                        "quantity_dispensed": it.quantity_dispensed,
                    }
                    for it in rx.items
                ],
            }
            for rx in prescriptions
        ],
        "lab_orders": [
            {
                "id": lo.id,
                "test_name": lo.test_name,
                "loinc_code": lo.loinc_code,
                "status": lo.status,
                "result_value": lo.result_value,
                "result_unit": lo.result_unit,
                "reference_range": lo.reference_range,
                "created_at": lo.created_at.isoformat() if lo.created_at else None,
            }
            for lo in labs
        ],
        "ocr_documents": [
            {
                "id": o.id,
                "filename": o.filename,
                "document_type": o.document_type,
                "status": o.status,
                "confidence_score": o.confidence_score,
                "extracted": json.loads(o.extracted_json or "{}"),
                "created_at": o.created_at.isoformat() if o.created_at else None,
            }
            for o in ocr_docs
        ],
    }


@router.patch("/{patient_id}/allergies")
def update_allergies(
    patient_id: str,
    payload: PatientAllergyUpdate,
    request: Request,
    user: User = Depends(require_roles(["patient", "doctor"])),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    require_patient_consent(db, patient_id=patient.id, user=user)

    patient.allergies_json = json.dumps(payload.allergies)
    if payload.chronic_conditions is not None:
        patient.chronic_conditions_json = json.dumps(payload.chronic_conditions)
    record_audit_event(
        db,
        action="ALLERGIES_UPDATED",
        resource_type="patient",
        resource_id=patient.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=user.tenant_id,
        ip_address=request.client.host if request.client else None,
        metadata={"allergy_count": len(payload.allergies)},
    )
    db.commit()
    return _serialize_patient(patient, include_pii=(user.role == "patient"), has_consent=True)
