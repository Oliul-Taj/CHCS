from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.entities import (
    AuditEvent,
    DispenseRecord,
    Doctor,
    Encounter,
    EpidemicOutbreak,
    HospitalAudit,
    Patient,
    Pharmacy,
    Prescription,
    Tenant,
    User,
)
from app.schemas.dto import HospitalAuditRequest, OutbreakCreateRequest
from app.services.grading import compute_hospital_grade

router = APIRouter(prefix="/analytics", tags=["Analytics, GIS & Verifiable Grading"])


@router.get("/overview")
def public_platform_stats(db: Session = Depends(get_db)):
    """Aggregate de-identified platform counts for landing page."""
    return {
        "patients": db.scalar(select(func.count(Patient.id))) or 0,
        "doctors": db.scalar(select(func.count(Doctor.id))) or 0,
        "facilities": db.scalar(select(func.count(Tenant.id))) or 0,
        "pharmacies": db.scalar(select(func.count(Pharmacy.id))) or 0,
        "encounters": db.scalar(select(func.count(Encounter.id))) or 0,
        "prescriptions": db.scalar(select(func.count(Prescription.id))) or 0,
        "dispense_events": db.scalar(select(func.count(DispenseRecord.id))) or 0,
        "audit_events": db.scalar(select(func.count(AuditEvent.seq))) or 0,
        "outbreak_clusters": db.scalar(select(func.count(EpidemicOutbreak.id))) or 0,
        "encryption_standard": "AES-256-GCM",
        "interop_standard": "HL7 FHIR R4",
        "compliance": "PDPA 2026 (Act No. 63)",
    }


@router.get("/facilities")
def list_facilities(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenants = db.execute(select(Tenant).order_by(Tenant.name)).scalars().all()
    latest_audits = {}
    for a in db.execute(select(HospitalAudit).order_by(desc(HospitalAudit.created_at))).scalars().all():
        if a.tenant_id not in latest_audits:
            latest_audits[a.tenant_id] = a

    out = []
    for t in tenants:
        aud = latest_audits.get(t.id)
        out.append(
            {
                "id": t.id,
                "code": t.code,
                "name": t.name,
                "name_bn": t.name_bn,
                "facility_type": t.facility_type,
                "license_number": t.license_number,
                "license_verified": t.license_verified,
                "division": t.division,
                "district": t.district,
                "lat": t.lat,
                "lon": t.lon,
                "plan_tier": t.plan_tier,
                "daily_patient_capacity": t.daily_patient_capacity,
                "latest_audit": (
                    {
                        "composite_score": aud.composite_score,
                        "grade": aud.grade,
                        "avg_wait_minutes": aud.avg_wait_minutes,
                        "infection_control_score": aud.infection_control_score,
                        "prescription_completeness_pct": aud.prescription_completeness_pct,
                        "pdpa_consent_coverage_pct": aud.pdpa_consent_coverage_pct,
                        "license_valid": aud.license_valid,
                        "notes": aud.notes,
                        "created_at": aud.created_at.isoformat() if aud.created_at else None,
                    }
                    if aud
                    else None
                ),
            }
        )
    return {"facilities": out}


@router.post("/hospital-audits", status_code=201)
def submit_hospital_audit(
    payload: HospitalAuditRequest,
    request: Request,
    user: User = Depends(require_roles(["hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, payload.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Facility tenant not found")
    if user.role == "hospital_admin" and user.tenant_id and user.tenant_id != tenant.id:
        raise HTTPException(status_code=403, detail="Hospital admins may only submit audits for their own facility")

    score, grade = compute_hospital_grade(
        avg_wait_minutes=payload.avg_wait_minutes,
        infection_control_score=payload.infection_control_score,
        prescription_completeness_pct=payload.prescription_completeness_pct,
        pdpa_consent_coverage_pct=payload.pdpa_consent_coverage_pct,
        license_valid=payload.license_valid,
    )

    audit = HospitalAudit(
        tenant_id=tenant.id,
        auditor_user_id=user.id,
        avg_wait_minutes=payload.avg_wait_minutes,
        infection_control_score=payload.infection_control_score,
        prescription_completeness_pct=payload.prescription_completeness_pct,
        pdpa_consent_coverage_pct=payload.pdpa_consent_coverage_pct,
        license_valid=payload.license_valid,
        composite_score=score,
        grade=grade,
        notes=payload.notes,
    )
    db.add(audit)
    db.flush()

    record_audit_event(
        db,
        action="HOSPITAL_AUDIT_SUBMITTED",
        resource_type="hospital_audit",
        resource_id=audit.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=tenant.id,
        ip_address=request.client.host if request.client else None,
        metadata={"facility": tenant.name, "composite_score": score, "grade": grade},
    )
    db.commit()

    return {
        "id": audit.id,
        "facility": tenant.name,
        "composite_score": score,
        "grade": grade,
    }


@router.get("/outbreaks")
def list_outbreaks(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.execute(select(EpidemicOutbreak).order_by(desc(EpidemicOutbreak.case_count))).scalars().all()
    return {
        "outbreaks": [
            {
                "id": o.id,
                "district": o.district,
                "division": o.division,
                "disease": o.disease,
                "icd10_code": o.icd10_code,
                "case_count": o.case_count,
                "severity": o.severity,
                "lat": o.lat,
                "lon": o.lon,
                "reported_at": o.reported_at.isoformat() if o.reported_at else None,
            }
            for o in rows
        ]
    }


@router.post("/outbreaks", status_code=201)
def report_outbreak(
    payload: OutbreakCreateRequest,
    user: User = Depends(require_roles(["hospital_admin", "regulator"])),
    db: Session = Depends(get_db),
):
    ob = EpidemicOutbreak(**payload.model_dump())
    db.add(ob)
    record_audit_event(
        db,
        action="OUTBREAK_REPORTED",
        resource_type="epidemic_outbreak",
        actor_id=user.id,
        actor_role=user.role,
        metadata={"district": payload.district, "disease": payload.disease, "cases": payload.case_count},
    )
    db.commit()
    db.refresh(ob)
    return {"id": ob.id, "district": ob.district, "disease": ob.disease, "severity": ob.severity}
