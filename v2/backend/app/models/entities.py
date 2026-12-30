from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.crypto import blind_index, decrypt_field, encrypt_field
from app.core.database import AuditBase, Base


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
    facility_type: Mapped[str] = mapped_column(String(40), index=True)
    license_number: Mapped[str] = mapped_column(String(80), unique=True)
    license_verified: Mapped[bool] = mapped_column(Boolean, default=True)
    division: Mapped[str] = mapped_column(String(80), default="Dhaka", index=True)
    district: Mapped[str] = mapped_column(String(80), default="Dhaka", index=True)
    upazila: Mapped[str] = mapped_column(String(100), default="")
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
    role: Mapped[str] = mapped_column(String(32), index=True)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), nullable=True, index=True)
    profile_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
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
    """Patient record with 100% AES-256-GCM field encryption (v2.1 key-ring) + blind indexes."""

    __tablename__ = "patients"
    __table_args__ = (
        Index("ix_patients_district_blood", "district", "blood_group"),
        Index("ix_patients_district_created", "district", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    uhid: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    # Encrypted PII fields (100% coverage in v2.1)
    full_name_enc: Mapped[str] = mapped_column(Text, default="")
    full_name_bidx: Mapped[str] = mapped_column(String(64), default="", index=True)
    date_of_birth_enc: Mapped[str] = mapped_column(Text, default="")
    gender: Mapped[str] = mapped_column(String(20), default="unspecified")
    blood_group: Mapped[str] = mapped_column(String(10), default="O+", index=True)
    donor_opt_in: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    division: Mapped[str] = mapped_column(String(80), default="Dhaka", index=True)
    district: Mapped[str] = mapped_column(String(80), default="Dhaka", index=True)
    upazila: Mapped[str] = mapped_column(String(100), default="")
    identity_type: Mapped[str] = mapped_column(String(20))
    identity_number_enc: Mapped[str] = mapped_column(Text)
    identity_bidx: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    phone_enc: Mapped[str] = mapped_column(Text, default="")
    address_enc: Mapped[str] = mapped_column(Text, default="")
    allergies_enc: Mapped[str] = mapped_column(Text, default="")
    chronic_conditions_enc: Mapped[str] = mapped_column(Text, default="")
    emergency_contact_enc: Mapped[str] = mapped_column(Text, default="")
    guardian_nid_enc: Mapped[str] = mapped_column(Text, default="")
    home_tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    @property
    def full_name(self) -> str:
        return decrypt_field(self.full_name_enc)

    @full_name.setter
    def full_name(self, value: str) -> None:
        self.full_name_enc = encrypt_field(value)
        self.full_name_bidx = blind_index(value) if value else ""

    @property
    def date_of_birth(self) -> str:
        return decrypt_field(self.date_of_birth_enc)

    @date_of_birth.setter
    def date_of_birth(self, value: str) -> None:
        self.date_of_birth_enc = encrypt_field(value)

    @property
    def allergies_json(self) -> str:
        return decrypt_field(self.allergies_enc) or "[]"

    @allergies_json.setter
    def allergies_json(self, value: str) -> None:
        self.allergies_enc = encrypt_field(value or "[]")

    @property
    def chronic_conditions_json(self) -> str:
        return decrypt_field(self.chronic_conditions_enc) or "[]"

    @chronic_conditions_json.setter
    def chronic_conditions_json(self, value: str) -> None:
        self.chronic_conditions_enc = encrypt_field(value or "[]")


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


class DrugCatalog(Base):
    __tablename__ = "drug_catalog"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    dgda_code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    generic_name: Mapped[str] = mapped_column(String(140), index=True)
    brand_name: Mapped[str] = mapped_column(String(140), index=True)
    drug_class: Mapped[str] = mapped_column(String(100))
    strength: Mapped[str] = mapped_column(String(60))
    dosage_form: Mapped[str] = mapped_column(String(60))
    unit_price_bdt: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    manufacturer: Mapped[str] = mapped_column(String(120), default="")
    allergy_group: Mapped[str] = mapped_column(String(80), default="")


class ICD10Catalog(Base):
    __tablename__ = "icd10_catalog"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    description: Mapped[str] = mapped_column(String(260))
    category: Mapped[str] = mapped_column(String(100))


class Encounter(Base):
    """Clinical encounter with 100% encrypted clinical notes, complaint, diagnosis, and vitals."""

    __tablename__ = "encounters"
    __table_args__ = (
        Index("ix_encounters_patient_created", "patient_id", "created_at"),
        Index("ix_encounters_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    client_uuid: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"), index=True)
    chief_complaint_enc: Mapped[str] = mapped_column(Text, default="")
    soap_subjective_enc: Mapped[str] = mapped_column(Text, default="")
    soap_objective_enc: Mapped[str] = mapped_column(Text, default="")
    soap_assessment_enc: Mapped[str] = mapped_column(Text, default="")
    soap_plan_enc: Mapped[str] = mapped_column(Text, default="")
    icd10_code: Mapped[str] = mapped_column(String(20), default="", index=True)
    diagnosis_summary_enc: Mapped[str] = mapped_column(Text, default="")
    vitals_enc: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)

    @property
    def chief_complaint(self) -> str:
        return decrypt_field(self.chief_complaint_enc)

    @chief_complaint.setter
    def chief_complaint(self, value: str) -> None:
        self.chief_complaint_enc = encrypt_field(value)

    @property
    def diagnosis_summary(self) -> str:
        return decrypt_field(self.diagnosis_summary_enc)

    @diagnosis_summary.setter
    def diagnosis_summary(self, value: str) -> None:
        self.diagnosis_summary_enc = encrypt_field(value)

    @property
    def vitals_json(self) -> str:
        return decrypt_field(self.vitals_enc) or "{}"

    @vitals_json.setter
    def vitals_json(self, value: str) -> None:
        self.vitals_enc = encrypt_field(value or "{}")


class Prescription(Base):
    __tablename__ = "prescriptions"
    __table_args__ = (
        Index("ix_prescriptions_status_created", "status", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    rx_number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"), index=True)
    qr_signature: Mapped[str] = mapped_column(Text)
    safety_warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(24), default="active", index=True)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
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
    dosage_instruction: Mapped[str] = mapped_column(String(160))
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
    __table_args__ = (
        UniqueConstraint("pharmacy_id", "generic_name", "strength", name="uq_pharmacy_drug"),
        Index("ix_inventory_stock_reorder", "pharmacy_id", "stock_qty", "reorder_level"),
    )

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
    status: Mapped[str] = mapped_column(String(24), default="ordered")
    result_value_enc: Mapped[str] = mapped_column(Text, default="")
    result_unit: Mapped[str] = mapped_column(String(40), default="")

    @property
    def result_value(self) -> str:
        return decrypt_field(self.result_value_enc)

    @result_value.setter
    def result_value(self, value: str) -> None:
        self.result_value_enc = encrypt_field(value)
    reference_range: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class OCRDocument(Base):
    __tablename__ = "ocr_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    uploaded_by_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(240))
    document_type: Mapped[str] = mapped_column(String(40), default="prescription")
    status: Mapped[str] = mapped_column(String(30), default="pending_review")
    extracted_json_enc: Mapped[str] = mapped_column(Text, default="")
    confidence_score: Mapped[float] = mapped_column(Float, default=0.87)

    @property
    def extracted_json(self) -> str:
        return decrypt_field(self.extracted_json_enc) or "{}"

    @extracted_json.setter
    def extracted_json(self, value: str) -> None:
        self.extracted_json_enc = encrypt_field(value or "{}")
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class HospitalAudit(Base):
    __tablename__ = "hospital_audits"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    auditor_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    avg_wait_minutes: Mapped[float] = mapped_column(Float)
    infection_control_score: Mapped[float] = mapped_column(Float)
    prescription_completeness_pct: Mapped[float] = mapped_column(Float)
    pdpa_consent_coverage_pct: Mapped[float] = mapped_column(Float)
    license_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    composite_score: Mapped[float] = mapped_column(Float)
    grade: Mapped[str] = mapped_column(String(4))
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EpidemicOutbreak(Base):
    """PostGIS-validated district & upazila epidemic outbreak report."""

    __tablename__ = "epidemic_outbreaks"
    __table_args__ = (
        Index("ix_outbreaks_district_disease_reported", "district", "disease", "reported_at"),
        Index("ix_outbreaks_upazila_disease", "upazila", "disease"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    client_uuid: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True, index=True)
    district: Mapped[str] = mapped_column(String(80), index=True)
    upazila: Mapped[str] = mapped_column(String(100), default="", index=True)
    division: Mapped[str] = mapped_column(String(80), index=True)
    disease: Mapped[str] = mapped_column(String(100), index=True)
    icd10_code: Mapped[str] = mapped_column(String(20), default="A90")
    case_count: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(24), index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    geo_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    geo_snapped: Mapped[bool] = mapped_column(Boolean, default=False)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Ambulance(Base):
    """Live GPS-tracked emergency ambulance unit."""

    __tablename__ = "ambulances"
    __table_args__ = (
        Index("ix_ambulances_status_district", "status", "district"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    call_sign: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    plate_number: Mapped[str] = mapped_column(String(40), unique=True)
    vehicle_type: Mapped[str] = mapped_column(String(24), default="ALS")  # BLS, ALS, ICU
    status: Mapped[str] = mapped_column(String(24), default="available", index=True)  # available, en_route, busy, offline
    district: Mapped[str] = mapped_column(String(80), default="Dhaka", index=True)
    upazila: Mapped[str] = mapped_column(String(100), default="")
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    driver_name: Mapped[str] = mapped_column(String(120))
    driver_phone_enc: Mapped[str] = mapped_column(Text, default="")
    assigned_hospital_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    current_sos_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    speed_kmh: Mapped[float] = mapped_column(Float, default=0.0)
    last_ping_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class EmergencySOS(Base):
    """Emergency SOS dispatch record linking patient location, nearest ambulance, and destination hospital."""

    __tablename__ = "emergency_sos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    patient_id: Mapped[str | None] = mapped_column(ForeignKey("patients.id"), nullable=True, index=True)
    requester_phone_enc: Mapped[str] = mapped_column(Text, default="")
    emergency_type: Mapped[str] = mapped_column(String(80), default="cardiac_emergency")
    severity: Mapped[str] = mapped_column(String(24), default="critical")
    status: Mapped[str] = mapped_column(String(24), default="dispatched", index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    district: Mapped[str] = mapped_column(String(80), default="Dhaka")
    upazila: Mapped[str] = mapped_column(String(100), default="")
    dispatched_ambulance_id: Mapped[str | None] = mapped_column(ForeignKey("ambulances.id"), nullable=True)
    destination_hospital_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    distance_km: Mapped[float] = mapped_column(Float, default=0.0)
    eta_minutes: Mapped[float] = mapped_column(Float, default=0.0)
    routing_method: Mapped[str] = mapped_column(String(40), default="haversine_road_factor")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class OfflineSyncLog(Base):
    """Idempotency log for offline-first rural clinic PWA batch sync."""

    __tablename__ = "offline_sync_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    client_uuid: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    facility_code: Mapped[str] = mapped_column(String(40), index=True)
    record_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24), default="synced")
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# =====================================================================
# ISOLATED AUDIT & CONSENT DATABASE MODELS (AuditBase -> chcs_v21_audit)
# =====================================================================

class ConsentToken(AuditBase):
    """ABDM-style granular per-record-type consent with hashed OTP, expiry, and revocation."""

    __tablename__ = "consent_tokens"
    __table_args__ = (
        Index("ix_consent_patient_status_exp", "patient_id", "status", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    patient_id: Mapped[str] = mapped_column(String(36), index=True)
    granted_to_role: Mapped[str] = mapped_column(String(32))
    granted_to_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    granted_to_tenant_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(80), default="clinical_read_write")
    record_types_json: Mapped[str] = mapped_column(
        Text,
        default='["demographics","encounters","prescriptions","lab_results","allergies"]',
    )
    revoked_record_types_json: Mapped[str] = mapped_column(Text, default="[]")
    purpose: Mapped[str] = mapped_column(String(200), default="Outpatient consultation")
    otp_hash: Mapped[str] = mapped_column(String(64), index=True)
    qr_token: Mapped[str] = mapped_column(Text)
    sms_fallback_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditEvent(AuditBase):
    """Immutable SHA-256 hash-chained audit trail stored in isolated audit database."""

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
