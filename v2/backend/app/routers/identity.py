from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.crypto import blind_index, mask_sensitive
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import Doctor, Patient, Pharmacy, User
from app.schemas.dto import IdentityVerifyRequest
from app.services.identity import resolve_identity, verify_porichoy_sandbox

router = APIRouter(prefix="/identity", tags=["Identity & Licensing"])


@router.post("/verify")
def verify_identity(
    payload: IdentityVerifyRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clean_id, id_type = resolve_identity(payload.raw_identifier)
    porichoy = verify_porichoy_sandbox(clean_id, id_type)

    patient = None
    if id_type == "uhid":
        patient = db.execute(select(Patient).where(Patient.uhid == clean_id)).scalar_one_or_none()
    elif id_type != "unknown":
        bidx = blind_index(clean_id)
        patient = db.execute(select(Patient).where(Patient.identity_bidx == bidx)).scalar_one_or_none()

    return {
        "normalized_identifier": mask_sensitive(clean_id, 4) if id_type != "uhid" else clean_id,
        "identity_type": id_type,
        "porichoy": porichoy,
        "found_in_chcs": patient is not None,
        "patient_summary": (
            {
                "id": patient.id,
                "uhid": patient.uhid,
                "full_name": patient.full_name,
                "blood_group": patient.blood_group,
                "district": patient.district,
            }
            if patient
            else None
        ),
    }


@router.get("/bmdc/{bmdc_license}")
def verify_bmdc(bmdc_license: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    doc = db.execute(select(Doctor).where(Doctor.bmdc_license == bmdc_license.upper().strip())).scalar_one_or_none()
    if not doc:
        return {"verified": False, "bmdc_license": bmdc_license.upper(), "message": "Not found in verified registry"}
    return {
        "verified": doc.bmdc_verified,
        "bmdc_license": doc.bmdc_license,
        "full_name": doc.full_name,
        "specialty": doc.specialty,
        "tenant_id": doc.tenant_id,
    }


@router.get("/dgda/{dgda_license}")
def verify_dgda(dgda_license: str, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    ph = db.execute(select(Pharmacy).where(Pharmacy.dgda_license == dgda_license.upper().strip())).scalar_one_or_none()
    if not ph:
        return {"verified": False, "dgda_license": dgda_license.upper(), "message": "Not found in DGDA registry"}
    return {
        "verified": ph.dgda_verified,
        "dgda_license": ph.dgda_license,
        "name": ph.name,
        "location": ph.location,
    }
