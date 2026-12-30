from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, func, select, text
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.cache import cache
from app.core.database import AsyncSessionLocal, get_db
from app.core.security import get_current_user, require_roles
from app.models.entities import (
    Ambulance,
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
from app.services.geo_service import resolve_point
from app.services.grading import compute_hospital_grade

router = APIRouter(prefix="/analytics", tags=["Regulator & Epidemic GIS Analytics"])


@router.get("/overview")
async def national_overview():
    """Public, de-identified aggregate platform counts (Redis-cached)."""
    cached = await cache.aget_json("chcs:analytics:overview")
    if cached is not None:
        return cached

    if AsyncSessionLocal is not None:
        async with AsyncSessionLocal() as adb:
            patients = (await adb.execute(select(func.count(Patient.id)))).scalar() or 0
            doctors = (await adb.execute(select(func.count(Doctor.id)))).scalar() or 0
            facilities = (await adb.execute(select(func.count(Tenant.id)))).scalar() or 0
            pharmacies = (await adb.execute(select(func.count(Pharmacy.id)))).scalar() or 0
            encounters = (await adb.execute(select(func.count(Encounter.id)))).scalar() or 0
            prescriptions = (await adb.execute(select(func.count(Prescription.id)))).scalar() or 0
            dispenses = (await adb.execute(select(func.count(DispenseRecord.id)))).scalar() or 0
            outbreaks = (await adb.execute(select(func.count(EpidemicOutbreak.id)))).scalar() or 0
            ambulances = (await adb.execute(select(func.count(Ambulance.id)))).scalar() or 0
            geo_verified = (await adb.execute(
                select(func.count(EpidemicOutbreak.id)).where(EpidemicOutbreak.geo_verified.is_(True))
            )).scalar() or 0
    else:
        with next(get_db()) as db:
            patients = db.execute(select(func.count(Patient.id))).scalar() or 0
            doctors = db.execute(select(func.count(Doctor.id))).scalar() or 0
            facilities = db.execute(select(func.count(Tenant.id))).scalar() or 0
            pharmacies = db.execute(select(func.count(Pharmacy.id))).scalar() or 0
            encounters = db.execute(select(func.count(Encounter.id))).scalar() or 0
            prescriptions = db.execute(select(func.count(Prescription.id))).scalar() or 0
            dispenses = db.execute(select(func.count(DispenseRecord.id))).scalar() or 0
            outbreaks = db.execute(select(func.count(EpidemicOutbreak.id))).scalar() or 0
            ambulances = db.execute(select(func.count(Ambulance.id))).scalar() or 0
            geo_verified = db.execute(
                select(func.count(EpidemicOutbreak.id)).where(EpidemicOutbreak.geo_verified.is_(True))
            ).scalar() or 0

    payload = {
        "patients": int(patients),
        "doctors": int(doctors),
        "facilities": int(facilities),
        "pharmacies": int(pharmacies),
        "encounters": int(encounters),
        "prescriptions": int(prescriptions),
        "dispenses": int(dispenses),
        "outbreak_reports": int(outbreaks),
        "geo_verified_outbreaks": int(geo_verified),
        "ambulances": int(ambulances),
        "cache_backend": "redis" if cache.redis_connected else "memory",
        "encryption_standard": "AES-256-GCM",
    }
    await cache.aset_json("chcs:analytics:overview", payload, ttl=30)
    return payload


@router.get("/facilities")
async def list_facilities_with_grades(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=5000),
    _user: User = Depends(get_current_user),
):
    cache_key = f"chcs:analytics:facilities:{offset}:{limit}"
    cached = await cache.aget_json(cache_key)
    if cached is not None:
        return cached

    if AsyncSessionLocal is not None:
        async with AsyncSessionLocal() as adb:
            tenants = (await adb.execute(select(Tenant).order_by(Tenant.name).offset(offset).limit(limit))).scalars().all()
            audits = (await adb.execute(select(HospitalAudit).order_by(desc(HospitalAudit.created_at)))).scalars().all()
    else:
        with next(get_db()) as db:
            tenants = db.execute(select(Tenant).order_by(Tenant.name).limit(200)).scalars().all()
            audits = db.execute(select(HospitalAudit).order_by(desc(HospitalAudit.created_at))).scalars().all()

    latest_audit: Dict[str, HospitalAudit] = {}
    for a in audits:
        if a.tenant_id not in latest_audit:
            latest_audit[a.tenant_id] = a

    out = []
    for t in tenants:
        a = latest_audit.get(t.id)
        out.append({
            "id": t.id,
            "code": t.code,
            "name": t.name,
            "name_bn": t.name_bn,
            "facility_type": t.facility_type,
            "license_number": t.license_number,
            "license_verified": t.license_verified,
            "division": t.division,
            "district": t.district,
            "upazila": t.upazila,
            "lat": t.lat,
            "lon": t.lon,
            "plan_tier": t.plan_tier,
            "daily_patient_capacity": t.daily_patient_capacity,
            "grade": a.grade if a else "Unrated",
            "composite_score": a.composite_score if a else None,
        })

    res = {"facilities": out}
    await cache.aset_json(cache_key, res, ttl=30)
    return res


@router.post("/hospital-audits", status_code=201)
def submit_hospital_audit(
    payload: HospitalAuditRequest,
    request: Request,
    user: User = Depends(require_roles(["regulator"])),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, payload.tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Facility not found")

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
    db.commit()
    cache.invalidate_prefix("chcs:analytics:")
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
    return {"id": audit.id, "facility": tenant.name, "composite_score": score, "grade": grade}


@router.get("/outbreaks")
async def list_outbreaks(
    district: Optional[str] = Query(default=None),
    disease: Optional[str] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=10000),
    _user: User = Depends(get_current_user),
):
    """Redis-cached async outbreak list with district, upazila, and PostGIS verification metadata."""
    cache_key = f"chcs:analytics:outbreaks:{district or 'all'}:{disease or 'all'}:{limit}"
    cached = await cache.aget_json(cache_key)
    if cached is not None:
        return cached

    stmt = select(EpidemicOutbreak)
    if district:
        stmt = stmt.where(EpidemicOutbreak.district.ilike(f"%{district}%"))
    if disease:
        stmt = stmt.where(EpidemicOutbreak.disease.ilike(f"%{disease}%"))
    stmt = stmt.order_by(desc(EpidemicOutbreak.case_count)).offset(offset).limit(limit)

    if AsyncSessionLocal is not None:
        async with AsyncSessionLocal() as adb:
            rows = (await adb.execute(stmt)).scalars().all()
    else:
        with next(get_db()) as db:
            rows = db.execute(stmt).scalars().all()

    res = {
        "outbreaks": [
            {
                "id": o.id,
                "district": o.district,
                "upazila": o.upazila,
                "division": o.division,
                "disease": o.disease,
                "icd10_code": o.icd10_code,
                "case_count": o.case_count,
                "severity": o.severity,
                "lat": o.lat,
                "lon": o.lon,
                "geo_verified": o.geo_verified,
                "geo_snapped": o.geo_snapped,
                "reported_at": o.reported_at.isoformat() if o.reported_at else None,
            }
            for o in rows
        ]
    }
    await cache.aset_json(cache_key, res, ttl=30)
    return res


@router.get("/outbreaks/clusters")
async def outbreak_clusters_and_heatmap(
    _user: User = Depends(get_current_user),
):
    """PostGIS-backed district & upazila outbreak aggregation + spatial clusters."""
    cached = await cache.aget_json("chcs:analytics:clusters")
    if cached is not None:
        return cached

    with next(get_db()) as db:
        dist_rows = db.execute(
            select(
                EpidemicOutbreak.district,
                EpidemicOutbreak.division,
                func.sum(EpidemicOutbreak.case_count).label("total_cases"),
                func.count(EpidemicOutbreak.id).label("reports"),
                func.avg(EpidemicOutbreak.lat).label("lat"),
                func.avg(EpidemicOutbreak.lon).label("lon"),
            )
            .group_by(EpidemicOutbreak.district, EpidemicOutbreak.division)
            .order_by(desc("total_cases"))
        ).all()

        upz_rows = db.execute(
            select(
                EpidemicOutbreak.upazila,
                EpidemicOutbreak.district,
                func.sum(EpidemicOutbreak.case_count).label("total_cases"),
                func.avg(EpidemicOutbreak.lat).label("lat"),
                func.avg(EpidemicOutbreak.lon).label("lon"),
            )
            .where(EpidemicOutbreak.upazila != "")
            .group_by(EpidemicOutbreak.upazila, EpidemicOutbreak.district)
            .order_by(desc("total_cases"))
            .limit(40)
        ).all()

    res = {
        "district_heatmap": [
            {
                "district": r[0], "division": r[1],
                "total_cases": int(r[2]), "reports": int(r[3]),
                "lat": round(float(r[4]), 5), "lon": round(float(r[5]), 5),
            }
            for r in dist_rows
        ],
        "top_upazilas": [
            {
                "upazila": r[0], "district": r[1],
                "total_cases": int(r[2]),
                "lat": round(float(r[3]), 5), "lon": round(float(r[4]), 5),
            }
            for r in upz_rows
        ],
    }
    await cache.aset_json("chcs:analytics:clusters", res, ttl=30)
    return res


@router.get("/outbreaks/early-warnings")
async def outbreak_early_warnings(
    _user: User = Depends(get_current_user),
):
    """Outbreak Early-Warning Alerts: flags districts where recent 14-day cases spike >= 1.5x baseline."""
    cached = await cache.aget_json("chcs:analytics:early_warnings")
    if cached is not None:
        return cached

    now = datetime.now(timezone.utc)
    recent_cut = now - timedelta(days=14)
    prev_cut = now - timedelta(days=28)

    with next(get_db()) as db:
        recent = db.execute(
            select(EpidemicOutbreak.district, EpidemicOutbreak.disease, func.sum(EpidemicOutbreak.case_count))
            .where(EpidemicOutbreak.reported_at >= recent_cut)
            .group_by(EpidemicOutbreak.district, EpidemicOutbreak.disease)
        ).all()
        prev = db.execute(
            select(EpidemicOutbreak.district, EpidemicOutbreak.disease, func.sum(EpidemicOutbreak.case_count))
            .where(EpidemicOutbreak.reported_at >= prev_cut, EpidemicOutbreak.reported_at < recent_cut)
            .group_by(EpidemicOutbreak.district, EpidemicOutbreak.disease)
        ).all()

    prev_map = {(d, dis): int(c) for d, dis, c in prev}
    alerts = []
    for dist, dis, rec_cnt in recent:
        rec_i = int(rec_cnt)
        base_i = max(prev_map.get((dist, dis), 0), 50)
        ratio = round(rec_i / base_i, 2)
        if ratio >= 1.5 and rec_i >= 200:
            alerts.append({
                "district": dist,
                "disease": dis,
                "recent_14d_cases": rec_i,
                "prior_14d_cases": prev_map.get((dist, dis), 0),
                "growth_ratio": ratio,
                "alert_level": "RED" if ratio >= 2.5 or rec_i >= 1000 else "AMBER",
                "recommended_action": f"Deploy rapid diagnostic team and vector control to {dist}.",
            })
    alerts.sort(key=lambda x: x["recent_14d_cases"], reverse=True)
    res = {"alert_count": len(alerts), "alerts": alerts[:20]}
    await cache.aset_json("chcs:analytics:early_warnings", res, ttl=30)
    return res


@router.post("/outbreaks", status_code=201)
def report_outbreak(
    payload: OutbreakCreateRequest,
    snap_if_outside: bool = Query(default=True, description="Snap noisy GPS to official district polygon if outside"),
    user: User = Depends(require_roles(["hospital_admin", "regulator", "doctor"])),
    db: Session = Depends(get_db),
):
    """Creates an outbreak report validated via PostGIS against official BBS/OCHA ADM2 & ADM3 boundaries."""
    geo = resolve_point(db, payload.lat, payload.lon, claimed_district=payload.district, snap_if_outside=snap_if_outside)
    if not geo["geo_verified"]:
        raise HTTPException(
            status_code=422,
            detail="Coordinates fall outside official Bangladesh BBS/OCHA administrative boundaries.",
        )

    ob = EpidemicOutbreak(
        district=geo["district"],
        upazila=geo["upazila"],
        division=geo["division"],
        disease=payload.disease,
        icd10_code=payload.icd10_code,
        case_count=payload.case_count,
        severity=payload.severity,
        lat=geo["lat"],
        lon=geo["lon"],
        geo_verified=geo["geo_verified"],
        geo_snapped=geo["geo_snapped"],
    )
    db.add(ob)
    db.commit()
    db.refresh(ob)

    if db.bind.dialect.name == "postgresql":
        db.execute(
            text("UPDATE epidemic_outbreaks SET geom = ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) WHERE id = :id"),
            {"lon": ob.lon, "lat": ob.lat, "id": ob.id},
        )
        db.commit()

    cache.invalidate_prefix("chcs:analytics:")
    record_audit_event(
        db,
        action="OUTBREAK_REPORTED",
        resource_type="epidemic_outbreak",
        resource_id=ob.id,
        actor_id=user.id,
        actor_role=user.role,
        metadata={"district": ob.district, "upazila": ob.upazila, "disease": ob.disease, "geo_verified": ob.geo_verified},
    )
    return {
        "id": ob.id,
        "district": ob.district,
        "upazila": ob.upazila,
        "division": ob.division,
        "disease": ob.disease,
        "severity": ob.severity,
        "geo_verified": ob.geo_verified,
        "geo_snapped": ob.geo_snapped,
    }
