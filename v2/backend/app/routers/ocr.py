from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.consent import require_patient_consent
from app.core.database import get_db
from app.core.security import get_current_user, require_roles
from app.models.entities import OCRDocument, Patient, User
from app.schemas.dto import OCRReviewRequest
from app.services.ocr_pipeline import extract_document_structured

router = APIRouter(prefix="/ocr", tags=["OCR Digitization (HITL)"])

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/png", "application/pdf"}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@router.post("/upload", status_code=201)
async def upload_document_for_ocr(
    request: Request,
    patient_id: str = Form(...),
    document_type: str = Form(default="prescription"),
    file: UploadFile = File(...),
    user: User = Depends(require_roles(["patient", "doctor", "hospital_admin"])),
    db: Session = Depends(get_db),
):
    patient = db.get(Patient, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    require_patient_consent(db, patient_id=patient.id, user=user)

    filename = Path(file.filename or "scan.jpg").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}",
        )
    if file.content_type and file.content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported content type '{file.content_type}'. Allowed: {sorted(ALLOWED_CONTENT_TYPES)}",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 10 MB limit")

    try:
        extracted = extract_document_structured(content, filename, document_type)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    doc = OCRDocument(
        patient_id=patient.id,
        uploaded_by_user_id=user.id,
        filename=filename,
        document_type=extracted["document_type"],
        status="pending_review",
        extracted_json=json.dumps(extracted),
        confidence_score=float(extracted.get("confidence", 0.87)),
    )
    db.add(doc)
    db.flush()
    record_audit_event(
        db,
        action="OCR_DOCUMENT_UPLOADED",
        resource_type="ocr_document",
        resource_id=doc.id,
        actor_id=user.id,
        actor_role=user.role,
        ip_address=request.client.host if request.client else None,
        metadata={
            "filename": doc.filename,
            "confidence": doc.confidence_score,
            "simulated": bool(extracted.get("simulated", False)),
        },
    )
    db.commit()
    db.refresh(doc)

    return {
        "id": doc.id,
        "status": doc.status,
        "filename": doc.filename,
        "confidence_score": doc.confidence_score,
        "simulated": bool(extracted.get("simulated", False)),
        "extracted": extracted,
    }


@router.get("")
def list_ocr_documents(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(OCRDocument).order_by(desc(OCRDocument.created_at)).limit(30)
    if user.role == "patient":
        stmt = stmt.where(OCRDocument.patient_id == user.profile_id)
    elif user.role in ("doctor", "hospital_admin"):
        stmt = stmt.where(OCRDocument.uploaded_by_user_id == user.id)
    rows = db.execute(stmt).scalars().all()
    return {
        "documents": [
            {
                "id": d.id,
                "patient_id": d.patient_id,
                "filename": d.filename,
                "document_type": d.document_type,
                "status": d.status,
                "confidence_score": d.confidence_score,
                "extracted": json.loads(d.extracted_json or "{}"),
                "created_at": d.created_at.isoformat() if d.created_at else None,
            }
            for d in rows
        ]
    }


@router.post("/{doc_id}/review")
def review_ocr_document(
    doc_id: str,
    payload: OCRReviewRequest,
    request: Request,
    user: User = Depends(require_roles(["patient", "doctor"])),
    db: Session = Depends(get_db),
):
    doc = db.get(OCRDocument, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="OCR document not found")
    require_patient_consent(db, patient_id=doc.patient_id, user=user)

    doc.status = payload.decision
    doc.reviewed_by_user_id = user.id
    if payload.corrected_data is not None:
        doc.extracted_json = json.dumps(payload.corrected_data)

    record_audit_event(
        db,
        action=f"OCR_{payload.decision.upper()}",
        resource_type="ocr_document",
        resource_id=doc.id,
        actor_id=user.id,
        actor_role=user.role,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {"id": doc.id, "status": doc.status, "reviewed_by": user.full_name}
