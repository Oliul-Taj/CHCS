from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.crypto import decrypt_field, encrypt_field, mask_sensitive
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import Ambulance, EmergencySOS, Tenant, User
from app.services.geo_service import compute_ambulance_eta, haversine_km, resolve_point

router = APIRouter(prefix="/ambulances", tags=["Live Ambulance & SOS"])


class AmbulanceHub:
    """WebSocket connection manager for live ambulance GPS telemetry & SOS alerts."""

    def __init__(self) -> None:
        self.clients: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self.clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)

    async def broadcast(self, message: Dict[str, Any]) -> None:
        dead = []
        raw = json.dumps(message, default=str)
        for ws in list(self.clients):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


hub = AmbulanceHub()


class LocationPingRequest(BaseModel):
    lat: float = Field(..., ge=20.0, le=27.0)
    lon: float = Field(..., ge=87.5, le=93.0)
    speed_kmh: float = Field(default=32.0, ge=0.0, le=180.0)
    status: Optional[str] = Field(default=None, pattern="^(available|en_route|busy|offline)$")


class SOSRequest(BaseModel):
    lat: float = Field(..., ge=20.0, le=27.0)
    lon: float = Field(..., ge=87.5, le=93.0)
    emergency_type: str = Field(default="cardiac_emergency", max_length=80)
    severity: str = Field(default="critical", pattern="^(moderate|high|critical)$")
    requester_phone: str = Field(default="+8801700000000", max_length=30)
    preferred_vehicle_type: Optional[str] = Field(default=None, pattern="^(BLS|ALS|ICU)$")


def _serialize_ambulance(a: Ambulance, hospital_name: str = "") -> Dict[str, Any]:
    return {
        "id": a.id,
        "call_sign": a.call_sign,
        "plate_number": a.plate_number,
        "vehicle_type": a.vehicle_type,
        "status": a.status,
        "district": a.district,
        "upazila": a.upazila,
        "lat": a.lat,
        "lon": a.lon,
        "driver_name": a.driver_name,
        "driver_phone_masked": mask_sensitive(decrypt_field(a.driver_phone_enc)),
        "assigned_hospital_id": a.assigned_hospital_id,
        "assigned_hospital_name": hospital_name,
        "current_sos_id": a.current_sos_id,
        "speed_kmh": a.speed_kmh,
        "last_ping_at": a.last_ping_at.isoformat() if a.last_ping_at else None,
    }


@router.get("")
def list_ambulances(
    district: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    lat: Optional[float] = Query(default=None),
    lon: Optional[float] = Query(default=None),
    radius_km: float = Query(default=50.0, ge=1.0, le=500.0),
    db: Session = Depends(get_db),
):
    stmt = select(Ambulance)
    if district:
        stmt = stmt.where(Ambulance.district.ilike(f"%{district}%"))
    if status_filter:
        stmt = stmt.where(Ambulance.status == status_filter)
    rows = db.execute(stmt.order_by(Ambulance.call_sign)).scalars().all()

    hosp_ids = {a.assigned_hospital_id for a in rows if a.assigned_hospital_id}
    hosp_map = {}
    if hosp_ids:
        for t in db.execute(select(Tenant).where(Tenant.id.in_(hosp_ids))).scalars().all():
            hosp_map[t.id] = t.name

    out = []
    for a in rows:
        item = _serialize_ambulance(a, hosp_map.get(a.assigned_hospital_id or "", ""))
        if lat is not None and lon is not None:
            dist_km, eta_min, method = compute_ambulance_eta(a.lat, a.lon, lat, lon)
            if dist_km > radius_km:
                continue
            item["distance_km"] = dist_km
            item["eta_minutes"] = eta_min
            item["routing_method"] = method
        out.append(item)

    if lat is not None and lon is not None:
        out.sort(key=lambda x: x.get("distance_km", 9999))

    return {
        "count": len(out),
        "summary": {
            "available": sum(1 for x in out if x["status"] == "available"),
            "en_route": sum(1 for x in out if x["status"] == "en_route"),
            "busy": sum(1 for x in out if x["status"] == "busy"),
        },
        "ambulances": out,
    }


@router.post("/{ambulance_id}/location")
async def update_ambulance_location(
    ambulance_id: str,
    payload: LocationPingRequest,
    db: Session = Depends(get_db),
):
    amb = db.get(Ambulance, ambulance_id)
    if not amb:
        raise HTTPException(status_code=404, detail="Ambulance not found")

    geo = resolve_point(db, payload.lat, payload.lon, claimed_district=amb.district, snap_if_outside=False)
    amb.lat = payload.lat
    amb.lon = payload.lon
    amb.speed_kmh = payload.speed_kmh
    if geo["geo_verified"]:
        amb.district = geo["district"]
        amb.upazila = geo["upazila"]
    if payload.status:
        amb.status = payload.status
    amb.last_ping_at = datetime.now(timezone.utc)
    db.commit()

    if db.bind.dialect.name == "postgresql":
        db.execute(
            text("UPDATE ambulances SET geom = ST_SetSRID(ST_MakePoint(:lon, :lat), 4326) WHERE id = :id"),
            {"lon": amb.lon, "lat": amb.lat, "id": amb.id},
        )
        db.commit()

    data = _serialize_ambulance(amb)
    await hub.broadcast({"event": "ambulance_location", "data": data})
    return data


@router.post("/sos", status_code=201)
async def trigger_emergency_sos(
    payload: SOSRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Emergency SOS: dispatches nearest available ambulance (PostGIS KNN + ETA) and assigns nearest hospital."""
    geo = resolve_point(db, payload.lat, payload.lon, snap_if_outside=False)

    # Find nearest available ambulance
    avail_stmt = select(Ambulance).where(Ambulance.status == "available")
    if payload.preferred_vehicle_type:
        avail_stmt = avail_stmt.where(Ambulance.vehicle_type == payload.preferred_vehicle_type)
    candidates = db.execute(avail_stmt).scalars().all()
    if not candidates and payload.preferred_vehicle_type:
        candidates = db.execute(select(Ambulance).where(Ambulance.status == "available")).scalars().all()
    if not candidates:
        raise HTTPException(status_code=503, detail="No available ambulances right now. Alerting 999 national dispatch.")

    best_amb = min(candidates, key=lambda a: haversine_km(a.lat, a.lon, payload.lat, payload.lon))
    dist_km, eta_min, method = compute_ambulance_eta(best_amb.lat, best_amb.lon, payload.lat, payload.lon)

    # Find nearest hospital destination
    hospitals = db.execute(select(Tenant).where(Tenant.facility_type == "hospital")).scalars().all()
    dest_hosp = min(hospitals, key=lambda h: haversine_km(h.lat, h.lon, payload.lat, payload.lon)) if hospitals else None

    sos = EmergencySOS(
        patient_id=user.profile_id if user.role == "patient" else None,
        requester_phone_enc=encrypt_field(payload.requester_phone),
        emergency_type=payload.emergency_type,
        severity=payload.severity,
        status="dispatched",
        lat=payload.lat,
        lon=payload.lon,
        district=geo["district"],
        upazila=geo["upazila"],
        dispatched_ambulance_id=best_amb.id,
        destination_hospital_id=dest_hosp.id if dest_hosp else None,
        distance_km=dist_km,
        eta_minutes=eta_min,
        routing_method=method,
    )
    db.add(sos)
    db.flush()

    best_amb.status = "en_route"
    best_amb.current_sos_id = sos.id
    best_amb.assigned_hospital_id = dest_hosp.id if dest_hosp else best_amb.assigned_hospital_id
    best_amb.speed_kmh = 42.0
    best_amb.last_ping_at = datetime.now(timezone.utc)
    db.commit()

    record_audit_event(
        db,
        action="EMERGENCY_SOS_DISPATCHED",
        resource_type="emergency_sos",
        resource_id=sos.id,
        actor_id=user.id,
        actor_role=user.role,
        metadata={
            "ambulance": best_amb.call_sign,
            "district": geo["district"],
            "upazila": geo["upazila"],
            "eta_minutes": eta_min,
            "distance_km": dist_km,
            "routing_method": method,
        },
    )

    resp = {
        "sos_id": sos.id,
        "status": sos.status,
        "emergency_type": sos.emergency_type,
        "severity": sos.severity,
        "location": {"lat": sos.lat, "lon": sos.lon, "district": sos.district, "upazila": sos.upazila},
        "dispatched_ambulance": _serialize_ambulance(best_amb, dest_hosp.name if dest_hosp else ""),
        "destination_hospital": {
            "id": dest_hosp.id,
            "name": dest_hosp.name,
            "district": dest_hosp.district,
            "lat": dest_hosp.lat,
            "lon": dest_hosp.lon,
        } if dest_hosp else None,
        "distance_km": dist_km,
        "eta_minutes": eta_min,
        "routing_method": method,
    }
    await hub.broadcast({"event": "sos_dispatched", "data": resp})
    return resp


@router.get("/sos/active")
def list_active_sos(db: Session = Depends(get_db)):
    rows = db.execute(
        select(EmergencySOS).order_by(EmergencySOS.created_at.desc()).limit(25)
    ).scalars().all()
    return {
        "sos_events": [
            {
                "id": s.id,
                "emergency_type": s.emergency_type,
                "severity": s.severity,
                "status": s.status,
                "lat": s.lat,
                "lon": s.lon,
                "district": s.district,
                "upazila": s.upazila,
                "dispatched_ambulance_id": s.dispatched_ambulance_id,
                "destination_hospital_id": s.destination_hospital_id,
                "distance_km": s.distance_km,
                "eta_minutes": s.eta_minutes,
                "routing_method": s.routing_method,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in rows
        ]
    }


@router.post("/simulate-tick")
async def simulate_ambulance_movement(db: Session = Depends(get_db)):
    """Moves en-route ambulances 20% closer to their active SOS target and broadcasts live GPS over WebSocket."""
    en_route = db.execute(select(Ambulance).where(Ambulance.status == "en_route")).scalars().all()
    moved = []
    for amb in en_route:
        if not amb.current_sos_id:
            continue
        sos = db.get(EmergencySOS, amb.current_sos_id)
        if not sos:
            continue
        amb.lat = round(amb.lat + (sos.lat - amb.lat) * 0.25, 5)
        amb.lon = round(amb.lon + (sos.lon - amb.lon) * 0.25, 5)
        amb.last_ping_at = datetime.now(timezone.utc)
        dist_km, eta_min, _ = compute_ambulance_eta(amb.lat, amb.lon, sos.lat, sos.lon)
        sos.distance_km = dist_km
        sos.eta_minutes = eta_min
        if dist_km < 0.4:
            amb.status = "busy"
            sos.status = "on_scene"
        moved.append({"call_sign": amb.call_sign, "lat": amb.lat, "lon": amb.lon, "eta_minutes": eta_min, "status": amb.status})
    db.commit()
    if moved:
        await hub.broadcast({"event": "ambulance_tick", "data": moved})
    return {"moved": len(moved), "units": moved}


@router.websocket("/ws")
async def ambulance_websocket(websocket: WebSocket):
    await hub.connect(websocket)
    try:
        await websocket.send_text(json.dumps({"event": "connected", "message": "CHCS Live Ambulance Stream ready"}))
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text(json.dumps({"event": "pong"}))
    except WebSocketDisconnect:
        hub.disconnect(websocket)
