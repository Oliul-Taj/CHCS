from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=4, max_length=128)
    totp_code: Optional[str] = Field(default=None, min_length=6, max_length=8)


class MFAConfirmRequest(BaseModel):
    totp_code: str = Field(..., min_length=6, max_length=8)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=160)
    role: str = Field(default="patient")
    identity_type: Optional[str] = "nid"
    identity_number: Optional[str] = None
    phone: Optional[str] = ""
    date_of_birth: Optional[str] = "1995-01-01"
    gender: Optional[str] = "unspecified"
    blood_group: Optional[str] = "O+"
    district: Optional[str] = "Dhaka"
    division: Optional[str] = "Dhaka"


class RefreshRequest(BaseModel):
    refresh_token: str


class IdentityVerifyRequest(BaseModel):
    raw_identifier: str


class ConsentCreateRequest(BaseModel):
    granted_to_role: str = Field(default="doctor")
    granted_to_tenant_id: Optional[str] = None
    purpose: str = Field(default="Outpatient consultation & e-prescription")
    duration_hours: int = Field(default=24, ge=1, le=720)


class ConsentRedeemRequest(BaseModel):
    patient_id: Optional[str] = None
    otp_code: Optional[str] = Field(default=None, min_length=6, max_length=12)
    qr_token: Optional[str] = None


class PrescriptionItemInput(BaseModel):
    dgda_code: str = ""
    generic_name: str = Field(..., min_length=2, max_length=140)
    brand_name: str = ""
    strength: str = ""
    dosage_instruction: str = Field(default="1+0+1 after meal")
    duration_days: int = Field(default=7, ge=1, le=180)
    quantity_prescribed: int = Field(default=14, ge=1, le=500)
    unit_price_bdt: float = Field(default=5.0, ge=0)


class SafetyCheckItemInput(BaseModel):
    generic_name: str = Field(..., min_length=1, max_length=140)


class SafetyCheckRequest(BaseModel):
    patient_id: Optional[str] = None
    items: List[SafetyCheckItemInput] = Field(default_factory=list)


class LabOrderInput(BaseModel):
    test_name: str
    loinc_code: str = ""


class EncounterCreateRequest(BaseModel):
    patient_id: str
    chief_complaint: str = Field(..., min_length=2, max_length=300)
    soap_subjective: str = ""
    soap_objective: str = ""
    soap_assessment: str = ""
    soap_plan: str = ""
    icd10_code: str = ""
    diagnosis_summary: str = ""
    vitals: Dict[str, Any] = Field(default_factory=dict)
    prescriptions: List[PrescriptionItemInput] = Field(default_factory=list)
    lab_orders: List[LabOrderInput] = Field(default_factory=list)
    override_safety_warnings: bool = False


class DispenseItemInput(BaseModel):
    prescription_item_id: str
    quantity: int = Field(..., ge=1, le=500)


class DispenseRequest(BaseModel):
    qr_token: str = Field(..., min_length=10)
    items: List[DispenseItemInput]


class HospitalAuditRequest(BaseModel):
    tenant_id: str
    avg_wait_minutes: float = Field(..., ge=0, le=300)
    infection_control_score: float = Field(..., ge=0, le=100)
    prescription_completeness_pct: float = Field(..., ge=0, le=100)
    pdpa_consent_coverage_pct: float = Field(..., ge=0, le=100)
    license_valid: bool = True
    notes: str = ""


class OCRReviewRequest(BaseModel):
    decision: str = Field(..., pattern="^(confirmed|rejected)$")
    corrected_data: Optional[Dict[str, Any]] = None


class PatientAllergyUpdate(BaseModel):
    allergies: List[str]
    chronic_conditions: Optional[List[str]] = None


class OutbreakCreateRequest(BaseModel):
    district: str
    division: str = "Dhaka"
    disease: str
    icd10_code: str = "A90"
    case_count: int = Field(..., ge=1)
    severity: str = Field(..., pattern="^(low|moderate|high|critical)$")
    lat: float
    lon: float
