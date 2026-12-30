from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.crypto import encrypt_field
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import (
    Encounter,
    EpidemicOutbreak,
    OfflineSyncLog,
    Patient,
    Pharmacy,
    PharmacyInventory,
    User,
)
from app.services.geo_service import resolve_point

router = APIRouter(tags=["Emergency, Blood Donors & Offline Sync"])

# ABO / Rh red-cell compatibility: recipient -> compatible donor blood groups
BLOOD_COMPATIBILITY: Dict[str, List[str]] = {
    "O-": ["O-"],
    "O+": ["O-", "O+"],
    "A-": ["O-", "A-"],
    "A+": ["O-", "O+", "A-", "A+"],
    "B-": ["O-", "B-"],
    "B+": ["O-", "O+", "B-", "B+"],
    "AB-": ["O-", "A-", "B-", "AB-"],
    "AB+": ["O-", "O+", "A-", "A+", "B-", "B+", "AB-", "AB+"],
}


@router.get("/emergency/blood-donors")
def match_blood_donors(
    blood_group: str = Query(..., description="Recipient blood group, e.g. O-, A+, AB+"),
    district: Optional[str] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Privacy-preserving blood donor availability lookup (no donor PII exposed without consent)."""
    bg = blood_group.strip().upper()
    compatible = BLOOD_COMPATIBILITY.get(bg, [bg])

    stmt = (
        select(Patient.district, Patient.blood_group, func.count(Patient.id))
        .where(Patient.donor_opt_in.is_(True), Patient.blood_group.in_(compatible))
        .group_by(Patient.district, Patient.blood_group)
    )
    if district:
        stmt = stmt.where(Patient.district.ilike(f"%{district}%"))

    rows = db.execute(stmt).all()
    by_district: Dict[str, Dict[str, int]] = {}
    total = 0
    for dist, grp, cnt in rows:
        by_district.setdefault(dist, {})[grp] = int(cnt)
        total += int(cnt)

    return {
        "recipient_blood_group": bg,
        "compatible_donor_groups": compatible,
        "total_opted_in_donors": total,
        "privacy_notice": "Donor identities remain encrypted; alerts are sent via consent-gated SMS relay.",
        "by_district": by_district,
    }


@router.get("/pharmacy/stock-alerts")
def pharmacy_stock_alerts(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Flags medicines at or below reorder threshold across pharmacies."""
    rows = db.execute(
        select(PharmacyInventory, Pharmacy)
        .join(Pharmacy, Pharmacy.id == PharmacyInventory.pharmacy_id)
        .where(PharmacyInventory.stock_qty <= PharmacyInventory.reorder_level)
        .order_by(PharmacyInventory.stock_qty.asc())
        .limit(100)
    ).all()

    alerts = [
        {
            "inventory_id": inv.id,
            "pharmacy_name": ph.name,
            "location": ph.location,
            "generic_name": inv.generic_name,
            "strength": inv.strength,
            "stock_qty": inv.stock_qty,
            "reorder_level": inv.reorder_level,
            "severity": "stockout" if inv.stock_qty == 0 else ("critical" if inv.stock_qty < inv.reorder_level * 0.4 else "low"),
        }
        for inv, ph in rows
    ]
    return {"alert_count": len(alerts), "alerts": alerts}


class OfflineSyncItem(BaseModel):
    client_uuid: str = Field(..., min_length=6, max_length=64)
    record_type: str = Field(..., pattern="^(outbreak|encounter)$")
    payload: Dict[str, Any]


class OfflineSyncBatchRequest(BaseModel):
    facility_code: str = Field(default="RURAL-CLINIC-01", max_length=40)
    items: List[OfflineSyncItem]


@router.post("/sync/batch")
def sync_offline_batch(
    req: OfflineSyncBatchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Idempotent offline-first PWA sync endpoint for rural community clinics."""
    synced = 0
    duplicates = 0
    errors: List[Dict[str, str]] = []

    for item in req.items:
        existing = db.execute(
            select(OfflineSyncLog).where(OfflineSyncLog.client_uuid == item.client_uuid)
        ).scalar_one_or_none()
        if existing:
            duplicates += 1
            continue

        try:
            if item.record_type == "outbreak":
                p = item.payload
                lat = float(p.get("lat", 23.78))
                lon = float(p.get("lon", 90.41))
                geo = resolve_point(db, lat, lon, claimed_district=p.get("district"), snap_if_outside=True)
                ob = EpidemicOutbreak(
                    client_uuid=item.client_uuid,
                    district=geo["district"],
                    upazila=geo["upazila"],
                    division=geo["division"],
                    disease=str(p.get("disease", "Dengue Fever")),
                    icd10_code=str(p.get("icd10_code", "A90")),
                    case_count=int(p.get("case_count", 1)),
                    severity=str(p.get("severity", "moderate")),
                    lat=geo["lat"],
                    lon=geo["lon"],
                    geo_verified=geo["geo_verified"],
                    geo_snapped=geo["geo_snapped"],
                )
                db.add(ob)
            elif item.record_type == "encounter":
                p = item.payload
                enc = Encounter(
                    client_uuid=item.client_uuid,
                    tenant_id=str(p.get("tenant_id") or user.tenant_id or ""),
                    patient_id=str(p["patient_id"]),
                    doctor_id=str(p["doctor_id"]),
                    chief_complaint_enc=encrypt_field(str(p.get("chief_complaint", ""))),
                    soap_subjective_enc=encrypt_field(str(p.get("soap_subjective", ""))),
                    soap_objective_enc=encrypt_field(str(p.get("soap_objective", ""))),
                    soap_assessment_enc=encrypt_field(str(p.get("soap_assessment", ""))),
                    soap_plan_enc=encrypt_field(str(p.get("soap_plan", ""))),
                    icd10_code=str(p.get("icd10_code", "")),
                    diagnosis_summary_enc=encrypt_field(str(p.get("diagnosis_summary", ""))),
                    vitals_enc=encrypt_field(json.dumps(p.get("vitals", {}))),
                )
                db.add(enc)

            db.add(OfflineSyncLog(
                client_uuid=item.client_uuid,
                facility_code=req.facility_code,
                record_type=item.record_type,
                status="synced",
            ))
            db.commit()
            synced += 1
        except Exception as exc:
            db.rollback()
            errors.append({"client_uuid": item.client_uuid, "error": str(exc)[:180]})

    record_audit_event(
        db,
        action="OFFLINE_BATCH_SYNCED",
        resource_type="offline_sync",
        actor_id=user.id,
        actor_role=user.role,
        metadata={"facility": req.facility_code, "synced": synced, "duplicates": duplicates, "errors": len(errors)},
    )
    return {"synced": synced, "duplicates_skipped": duplicates, "errors": errors}
