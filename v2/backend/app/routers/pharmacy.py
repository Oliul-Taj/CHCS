from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.crypto import verify_qr_payload
from app.core.database import get_db
from app.core.security import require_roles
from app.models.entities import (
    DispenseRecord,
    Patient,
    Pharmacy,
    PharmacyInventory,
    Prescription,
    PrescriptionItem,
    User,
)
from app.schemas.dto import DispenseRequest

router = APIRouter(prefix="/pharmacy", tags=["Pharmacy Zero-Knowledge POS"])


def _siloed_prescription_view(rx: Prescription, patient_uhid: str) -> dict:
    """Zero-knowledge RBAC projection: NEVER exposes diagnosis, ICD-10, or SOAP notes."""
    return {
        "prescription_id": rx.id,
        "rx_number": rx.rx_number,
        "patient_uhid": patient_uhid,
        "status": rx.status,
        "valid_until": rx.valid_until.isoformat() if rx.valid_until else None,
        "privacy_notice": "ZERO_KNOWLEDGE_SILO_ACTIVE: Clinical diagnosis, ICD-10 & SOAP notes redacted.",
        "items": [
            {
                "id": it.id,
                "generic_name": it.generic_name,
                "brand_name": it.brand_name,
                "strength": it.strength,
                "dosage_instruction": it.dosage_instruction,
                "quantity_prescribed": it.quantity_prescribed,
                "quantity_dispensed": it.quantity_dispensed,
                "remaining_qty": max(0, it.quantity_prescribed - it.quantity_dispensed),
                "unit_price_bdt": it.unit_price_bdt,
            }
            for it in rx.items
        ],
    }


def _verify_rx_qr_token(qr_token: str) -> str:
    decoded = verify_qr_payload(qr_token)
    if not decoded or decoded.get("kind") != "rx" or not decoded.get("rx_number"):
        raise HTTPException(status_code=400, detail="Invalid, expired, or tampered prescription QR signature")
    return str(decoded["rx_number"]).strip().upper()


@router.get("/lookup")
def lookup_prescription_siloed(
    qr_token: Optional[str] = Query(default=None),
    request: Request = None,
    user: User = Depends(require_roles(["pharmacy", "regulator"])),
    db: Session = Depends(get_db),
):
    """Zero-knowledge prescription lookup. Requires a valid HMAC-signed QR token."""
    if not qr_token:
        raise HTTPException(
            status_code=400,
            detail="Signed qr_token is required for pharmacy prescription lookup (raw rx_number alone is not accepted)",
        )
    target_rx_num = _verify_rx_qr_token(qr_token)

    rx = db.execute(select(Prescription).where(Prescription.rx_number == target_rx_num)).scalar_one_or_none()
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")

    patient = db.get(Patient, rx.patient_id)
    record_audit_event(
        db,
        action="PHARMACY_QR_LOOKUP",
        resource_type="prescription",
        resource_id=rx.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=user.tenant_id,
        ip_address=request.client.host if request and request.client else None,
        metadata={"rx_number": rx.rx_number, "siloed": True},
        commit=True,
    )
    return _siloed_prescription_view(rx, patient.uhid if patient else "UNKNOWN")


@router.get("/prescriptions")
def list_dispensed_prescriptions_siloed(
    user: User = Depends(require_roles(["pharmacy", "regulator"])),
    db: Session = Depends(get_db),
):
    """Returns only prescriptions already dispensed by this pharmacy (never unscoped patient listings)."""
    if user.role == "pharmacy":
        ph = db.get(Pharmacy, user.profile_id) if user.profile_id else None
        if not ph:
            return {"prescriptions": []}
        dispensed_rx_ids = (
            db.execute(
                select(DispenseRecord.prescription_id)
                .where(DispenseRecord.pharmacy_id == ph.id)
                .order_by(desc(DispenseRecord.created_at))
                .limit(25)
            )
            .scalars()
            .all()
        )
        seen: list[str] = []
        for rx_id in dispensed_rx_ids:
            if rx_id not in seen:
                seen.append(rx_id)
        rows = [rx for rx_id in seen if (rx := db.get(Prescription, rx_id)) is not None]
    else:
        # Regulator sees only prescriptions with recorded dispense events (siloed view)
        dispensed_rx_ids = (
            db.execute(
                select(DispenseRecord.prescription_id)
                .order_by(desc(DispenseRecord.created_at))
                .limit(25)
            )
            .scalars()
            .all()
        )
        seen = []
        for rx_id in dispensed_rx_ids:
            if rx_id not in seen:
                seen.append(rx_id)
        rows = [rx for rx_id in seen if (rx := db.get(Prescription, rx_id)) is not None]

    out = []
    for rx in rows:
        p = db.get(Patient, rx.patient_id)
        out.append(_siloed_prescription_view(rx, p.uhid if p else "UNKNOWN"))
    return {"prescriptions": out}


@router.get("/inventory")
def get_inventory(
    user: User = Depends(require_roles(["pharmacy", "regulator"])),
    db: Session = Depends(get_db),
):
    ph = db.get(Pharmacy, user.profile_id) if user.profile_id else db.execute(select(Pharmacy)).scalars().first()
    if not ph:
        return {"pharmacy": None, "items": []}
    items = db.execute(
        select(PharmacyInventory).where(PharmacyInventory.pharmacy_id == ph.id)
    ).scalars().all()
    return {
        "pharmacy": {"id": ph.id, "name": ph.name, "dgda_license": ph.dgda_license, "location": ph.location},
        "items": [
            {
                "id": it.id,
                "generic_name": it.generic_name,
                "strength": it.strength,
                "stock_qty": it.stock_qty,
                "reorder_level": it.reorder_level,
                "unit_price_bdt": it.unit_price_bdt,
                "low_stock": it.stock_qty <= it.reorder_level,
            }
            for it in items
        ],
    }


@router.post("/dispense", status_code=201)
def dispense_prescription(
    payload: DispenseRequest,
    request: Request,
    user: User = Depends(require_roles(["pharmacy"])),
    db: Session = Depends(get_db),
):
    target_rx_num = _verify_rx_qr_token(payload.qr_token)

    rx = db.execute(select(Prescription).where(Prescription.rx_number == target_rx_num)).scalar_one_or_none()
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found")
    if rx.status == "cancelled":
        raise HTTPException(status_code=400, detail="Prescription has been cancelled")
    vu = rx.valid_until
    if vu is not None:
        if vu.tzinfo is None:
            vu = vu.replace(tzinfo=timezone.utc)
        if vu < datetime.now(timezone.utc):
            raise HTTPException(status_code=400, detail="Prescription has expired")

    ph = db.get(Pharmacy, user.profile_id) if user.profile_id else None
    if not ph:
        raise HTTPException(status_code=403, detail="Verified pharmacy profile is not linked to this account")

    item_map = {it.id: it for it in rx.items}
    line_items = []
    subtotal = 0.0

    for req_it in payload.items:
        pitem: Optional[PrescriptionItem] = item_map.get(req_it.prescription_item_id)
        if not pitem:
            raise HTTPException(status_code=404, detail=f"Prescription item {req_it.prescription_item_id} not found")
        remaining = pitem.quantity_prescribed - pitem.quantity_dispensed
        if req_it.quantity > remaining:
            raise HTTPException(
                status_code=400,
                detail=f"Requested {req_it.quantity} of {pitem.generic_name}, but only {remaining} remaining",
            )
        pitem.quantity_dispensed += req_it.quantity

        inv = db.execute(
            select(PharmacyInventory).where(
                PharmacyInventory.pharmacy_id == ph.id,
                PharmacyInventory.generic_name.ilike(pitem.generic_name),
            )
        ).scalars().first()
        if inv:
            inv.stock_qty = max(0, inv.stock_qty - req_it.quantity)

        line_total = round(req_it.quantity * pitem.unit_price_bdt, 2)
        subtotal += line_total
        line_items.append(
            {
                "generic_name": pitem.generic_name,
                "strength": pitem.strength,
                "quantity": req_it.quantity,
                "unit_price_bdt": pitem.unit_price_bdt,
                "line_total_bdt": line_total,
            }
        )

    if all(it.quantity_dispensed >= it.quantity_prescribed for it in rx.items):
        rx.status = "dispensed"
    elif any(it.quantity_dispensed > 0 for it in rx.items):
        rx.status = "partial"

    vat = round(subtotal * 0.05, 2)
    total = round(subtotal + vat, 2)
    receipt_no = f"RCP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

    rec = DispenseRecord(
        receipt_number=receipt_no,
        prescription_id=rx.id,
        pharmacy_id=ph.id,
        dispensed_by_user_id=user.id,
        items_json=json.dumps(line_items),
        subtotal_bdt=round(subtotal, 2),
        vat_bdt=vat,
        total_bdt=total,
    )
    db.add(rec)
    record_audit_event(
        db,
        action="PRESCRIPTION_DISPENSED",
        resource_type="prescription",
        resource_id=rx.id,
        actor_id=user.id,
        actor_role=user.role,
        tenant_id=ph.tenant_id,
        ip_address=request.client.host if request.client else None,
        metadata={"receipt_number": receipt_no, "new_status": rx.status, "total_bdt": total},
    )
    db.commit()

    return {
        "receipt_number": receipt_no,
        "pharmacy": ph.name,
        "dgda_license": ph.dgda_license,
        "rx_number": rx.rx_number,
        "rx_status": rx.status,
        "items": line_items,
        "subtotal_bdt": round(subtotal, 2),
        "vat_5pct_bdt": vat,
        "total_bdt": total,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
