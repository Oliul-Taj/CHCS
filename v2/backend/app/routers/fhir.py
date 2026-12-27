from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.consent import require_patient_consent
from app.core.database import get_db
from app.core.security import require_roles
from app.models.entities import Encounter, LabOrder, Patient, Prescription, User
from app.services.fhir_mapper import (
    capability_statement,
    to_fhir_diagnostic_report,
    to_fhir_encounter,
    to_fhir_medication_requests,
    to_fhir_observations,
    to_fhir_patient,
)

router = APIRouter(prefix="/fhir/r4", tags=["HL7 FHIR R4 Interoperability"])


@router.get("/metadata")
def fhir_metadata():
    return capability_statement()


@router.get("/Patient/{patient_id}")
def fhir_patient(
    patient_id: str,
    user: User = Depends(require_roles(["patient", "doctor", "hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    p = db.get(Patient, patient_id)
    if not p:
        raise HTTPException(status_code=404, detail="FHIR Patient not found")
    require_patient_consent(db, patient_id=p.id, user=user, allow_regulator=True)
    return to_fhir_patient(p)


@router.get("/Encounter")
def fhir_encounters(
    patient: str = Query(...),
    user: User = Depends(require_roles(["patient", "doctor", "hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    p = db.get(Patient, patient)
    if not p:
        raise HTTPException(status_code=404, detail="Patient not found")
    require_patient_consent(db, patient_id=p.id, user=user, allow_regulator=True)
    rows = db.execute(select(Encounter).where(Encounter.patient_id == p.id)).scalars().all()
    entries = [{"resource": to_fhir_encounter(e, p.uhid)} for e in rows]
    return {"resourceType": "Bundle", "type": "searchset", "total": len(entries), "entry": entries}


@router.get("/Observation")
def fhir_observations(
    patient: str = Query(...),
    user: User = Depends(require_roles(["patient", "doctor", "hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    p = db.get(Patient, patient)
    if not p:
        raise HTTPException(status_code=404, detail="Patient not found")
    require_patient_consent(db, patient_id=p.id, user=user, allow_regulator=True)
    rows = db.execute(select(Encounter).where(Encounter.patient_id == p.id)).scalars().all()
    entries = []
    for e in rows:
        for obs in to_fhir_observations(e):
            entries.append({"resource": obs})
    return {"resourceType": "Bundle", "type": "searchset", "total": len(entries), "entry": entries}


@router.get("/MedicationRequest")
def fhir_medication_requests(
    patient: str = Query(...),
    user: User = Depends(require_roles(["patient", "doctor", "hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    p = db.get(Patient, patient)
    if not p:
        raise HTTPException(status_code=404, detail="Patient not found")
    require_patient_consent(db, patient_id=p.id, user=user, allow_regulator=True)
    rows = db.execute(select(Prescription).where(Prescription.patient_id == p.id)).scalars().all()
    entries = []
    for rx in rows:
        for mr in to_fhir_medication_requests(rx):
            entries.append({"resource": mr})
    return {"resourceType": "Bundle", "type": "searchset", "total": len(entries), "entry": entries}


@router.get("/DiagnosticReport")
def fhir_diagnostic_reports(
    patient: str = Query(...),
    user: User = Depends(require_roles(["patient", "doctor", "hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    p = db.get(Patient, patient)
    if not p:
        raise HTTPException(status_code=404, detail="Patient not found")
    require_patient_consent(db, patient_id=p.id, user=user, allow_regulator=True)
    rows = db.execute(select(LabOrder).where(LabOrder.patient_id == p.id)).scalars().all()
    entries = [{"resource": to_fhir_diagnostic_report(lo)} for lo in rows]
    return {"resourceType": "Bundle", "type": "searchset", "total": len(entries), "entry": entries}
