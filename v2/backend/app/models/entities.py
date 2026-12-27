from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _uuid() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Tenant(Base):
    """Multi-tenant facility (hospital, clinic, diagnostic center, pharmacy chain)."""

    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    name_bn: Mapped[str] = mapped_column(String(200), default="")
    facility_type: Mapped[str] = mapped_column(String(40))  # hospital, clinic, pharmacy, regulator
    license_number: Mapped[str] = mapped_column(String(80), unique=True)
    license_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    division: Mapped[str] = mapped_column(String(80), default="Dhaka")
    district: Mapped[str] = mapped_column(String(80), default="Dhaka")
    lat: Mapped[float] = mapped_column(Float, default=23.7806)
    lon: Mapped[float] = mapped_column(Float, default=90.4193)
    plan_tier: Mapped[str] = mapped_column(String(40), default="clinic_pro")
    daily_patient_capacity: Mapped[int] = mapped_column(Integer, default=200)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(32), index=True)  # patient, doctor, hospital_admin, pharmacy, regulator
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    profile_id: Mapped[str | None] = mapped_column(String(36), nullable=True)  # patient_id / doctor_id / pharmacy_id
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Patient(Base):
    """Patient record with AES-256-GCM encrypted PII/PHI + blind index lookups."""

    __tablename__ = "patients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    uhid: Mapped[str] = mapped_column(String(40), unique=True, index=True)  # e.g., BD-UHID-000101
    full_name: Mapped[str] = mapped_column(String(160))
    date_of_birth: Mapped[str] = mapped_column(String(20))
    gender: Mapped[str] = mapped_column(String(20), default="unspecified")
    blood_group: Mapped[str] = mapped_column(String(10), default="O+")
    division: Mapped[str] = mapped_column(String(80), default="Dhaka")
    district: Mapped[str] = mapped_column(String(80), default="Dhaka")
    # Encrypted PII fields (AES-256-GCM)
    identity_type: Mapped[str] = mapped_column(String(20))  # nid, bc, passport
    identity_number_enc: Mapped[str] = mapped_column(Text)
    identity_bidx: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    phone_enc: Mapped[str] = mapped_column(Text, default="")
    address_enc: Mapped[str] = mapped_column(Text, default="")
    allergies_json: Mapped[str] = mapped_column(Text, default="[]")
    chronic_conditions_json: Mapped[str] = mapped_column(Text, default="[]")
    emergency_contact_enc: Mapped[str] = mapped_column(Text, default="")
    guardian_nid_enc: Mapped[str] = mapped_column(Text, default="")
    home_tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    bmdc_license: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    bmdc_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    specialty: Mapped[str] = mapped_column(String(120))
    designation: Mapped[str] = mapped_column(String(120), default="Consultant")
    consultation_fee_bdt: Mapped[int] = mapped_column(Integer, default=800)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Pharmacy(Base):
    __tablename__ = "pharmacies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    dgda_license: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    dgda_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    location: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ConsentToken(Base):
    """PDPA 2026 explicit time-bound patient consent for cross-facility access."""

    __tablename__ = "consent_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    granted_to_role: Mapped[str] = mapped_column(String(32))  # doctor, hospital_admin, pharmacy
    granted_to_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    granted_to_tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(80), default="clinical_read_write")
    purpose: Mapped[str] = mapped_column(String(200), default="Outpatient consultation")
    otp_code: Mapped[str] = mapped_column(String(12))
    qr_token: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active, revoked, expired
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class DrugCatalog(Base):
    __tablename__ = "drug_catalog"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    dgda_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    generic_name: Mapped[str] = mapped_column(String(140), index=True)
    brand_name: Mapped[str] = mapped_column(String(140), index=True)
    drug_class: Mapped[str] = mapped_column(String(100))
    strength: Mapped[str] = mapped_column(String(60))
    dosage_form: Mapped[str] = mapped_column(String(60))
    unit_price_bdt: Mapped[float] = mapped_column(Float, default=5.0)
    manufacturer: Mapped[str] = mapped_column(String(120), default="Square Pharmaceuticals")
    allergy_group: Mapped[str] = mapped_column(String(80), default="")


class ICD10Catalog(Base):
    __tablename__ = "icd10_catalog"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    description: Mapped[str] = mapped_column(String(260))
    category: Mapped[str] = mapped_column(String(100))


class Encounter(Base):
    """Structured SOAP clinical encounter (sensitive notes AES-256-GCM encrypted)."""

    __tablename__ = "encounters"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"), index=True)
    chief_complaint: Mapped[str] = mapped_column(String(300))
    soap_subjective_enc: Mapped[str] = mapped_column(Text, default="")
    soap_objective_enc: Mapped[str] = mapped_column(Text, default="")
    soap_assessment_enc: Mapped[str] = mapped_column(Text, default="")
    soap_plan_enc: Mapped[str] = mapped_column(Text, default="")
    icd10_code: Mapped[str] = mapped_column(String(20), default="")
    diagnosis_summary: Mapped[str] = mapped_column(String(240), default="")
    vitals_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Prescription(Base):
    __tablename__ = "prescriptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    rx_number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"), index=True)
    qr_signature: Mapped[str] = mapped_column(Text)
    safety_warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(24), default="active")  # active, partial, dispensed, cancelled
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    items: Mapped[list["PrescriptionItem"]] = relationship(
        back_populates="prescription", cascade="all, delete-orphan"
    )


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    prescription_id: Mapped[str] = mapped_column(ForeignKey("prescriptions.id"), index=True)
    dgda_code: Mapped[str] = mapped_column(String(40), default="")
    generic_name: Mapped[str] = mapped_column(String(140))
    brand_name: Mapped[str] = mapped_column(String(140), default="")
    strength: Mapped[str] = mapped_column(String(60), default="")
    dosage_instruction: Mapped[str] = mapped_column(String(160))  # e.g., 1+0+1 after meal
    duration_days: Mapped[int] = mapped_column(Integer, default=7)
    quantity_prescribed: Mapped[int] = mapped_column(Integer, default=14)
    quantity_dispensed: Mapped[int] = mapped_column(Integer, default=0)
    unit_price_bdt: Mapped[float] = mapped_column(Float, default=5.0)

    prescription: Mapped[Prescription] = relationship(back_populates="items")


class DispenseRecord(Base):
    __tablename__ = "dispense_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    receipt_number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    prescription_id: Mapped[str] = mapped_column(ForeignKey("prescriptions.id"), index=True)
    pharmacy_id: Mapped[str] = mapped_column(ForeignKey("pharmacies.id"), index=True)
    dispensed_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    items_json: Mapped[str] = mapped_column(Text)
    subtotal_bdt: Mapped[float] = mapped_column(Float)
    vat_bdt: Mapped[float] = mapped_column(Float)
    total_bdt: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PharmacyInventory(Base):
    __tablename__ = "pharmacy_inventory"
    __table_args__ = (UniqueConstraint("pharmacy_id", "generic_name", "strength", name="uq_pharm_drug"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    pharmacy_id: Mapped[str] = mapped_column(ForeignKey("pharmacies.id"), index=True)
    generic_name: Mapped[str] = mapped_column(String(140))
    strength: Mapped[str] = mapped_column(String(60), default="")
    stock_qty: Mapped[int] = mapped_column(Integer, default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, default=50)
    unit_price_bdt: Mapped[float] = mapped_column(Float, default=5.0)


class LabOrder(Base):
    __tablename__ = "lab_orders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    test_name: Mapped[str] = mapped_column(String(160))
    loinc_code: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(24), default="ordered")  # ordered, completed
    result_value: Mapped[str] = mapped_column(String(160), default="")
    result_unit: Mapped[str] = mapped_column(String(40), default="")
    reference_range: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class OCRDocument(Base):
    """Async OCR digitization record with human-in-the-loop review status."""

    __tablename__ = "ocr_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    uploaded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(240))
    document_type: Mapped[str] = mapped_column(String(40), default="prescription")
    status: Mapped[str] = mapped_column(String(30), default="pending_review")  # pending_review, confirmed, rejected
    extracted_json: Mapped[str] = mapped_column(Text, default="{}")
    confidence_score: Mapped[float] = mapped_column(Float, default=0.87)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HospitalAudit(Base):
    """Objective verifiable operational quality metrics for hospital grading."""

    __tablename__ = "hospital_audits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    auditor_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    avg_wait_minutes: Mapped[float] = mapped_column(Float)
    infection_control_score: Mapped[float] = mapped_column(Float)  # 0..100
    prescription_completeness_pct: Mapped[float] = mapped_column(Float)  # 0..100
    pdpa_consent_coverage_pct: Mapped[float] = mapped_column(Float)  # 0..100
    license_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    composite_score: Mapped[float] = mapped_column(Float)
    grade: Mapped[str] = mapped_column(String(4))  # A+, A, B, C, D
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EpidemicOutbreak(Base):
    __tablename__ = "epidemic_outbreaks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    district: Mapped[str] = mapped_column(String(80), index=True)
    division: Mapped[str] = mapped_column(String(80))
    disease: Mapped[str] = mapped_column(String(100), index=True)
    icd10_code: Mapped[str] = mapped_column(String(20), default="A90")
    case_count: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(24))  # low, moderate, high, critical
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditEvent(Base):
    """Immutable append-only SHA-256 hash-chained audit ledger (PDPA 2026)."""

    __tablename__ = "audit_events"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    timestamp_iso: Mapped[str] = mapped_column(String(48), index=True)
    tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    resource_type: Mapped[str] = mapped_column(String(60))
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    prev_hash: Mapped[str] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
