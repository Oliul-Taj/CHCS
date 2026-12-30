"""Initial CHCS v2 schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-24
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_bn", sa.String(200), nullable=False, server_default=""),
        sa.Column("facility_type", sa.String(40), nullable=False),
        sa.Column("license_number", sa.String(80), nullable=False, unique=True),
        sa.Column("license_verified", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("division", sa.String(80), nullable=False, server_default="Dhaka"),
        sa.Column("district", sa.String(80), nullable=False, server_default="Dhaka"),
        sa.Column("lat", sa.Float(), nullable=False, server_default="23.7806"),
        sa.Column("lon", sa.Float(), nullable=False, server_default="90.4193"),
        sa.Column("plan_tier", sa.String(40), nullable=False, server_default="clinic_pro"),
        sa.Column("daily_patient_capacity", sa.Integer(), nullable=False, server_default="200"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tenants_code", "tenants", ["code"], unique=True)

    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("email", sa.String(160), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=True),
        sa.Column("profile_id", sa.String(36), nullable=True),
        sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("mfa_secret_enc", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])

    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"], unique=True)

    op.create_table(
        "patients",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("uhid", sa.String(40), nullable=False, unique=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("date_of_birth", sa.String(20), nullable=False),
        sa.Column("gender", sa.String(20), nullable=False, server_default="unspecified"),
        sa.Column("blood_group", sa.String(10), nullable=False, server_default="O+"),
        sa.Column("division", sa.String(80), nullable=False, server_default="Dhaka"),
        sa.Column("district", sa.String(80), nullable=False, server_default="Dhaka"),
        sa.Column("identity_type", sa.String(24), nullable=False, server_default="nid"),
        sa.Column("identity_number_enc", sa.Text(), nullable=False),
        sa.Column("identity_bidx", sa.String(128), nullable=False, unique=True),
        sa.Column("phone_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("address_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("allergies_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("chronic_conditions_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("emergency_contact_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("guardian_nid_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_patients_uhid", "patients", ["uhid"], unique=True)
    op.create_index("ix_patients_identity_bidx", "patients", ["identity_bidx"], unique=True)

    op.create_table(
        "doctors",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("bmdc_license", sa.String(40), nullable=False, unique=True),
        sa.Column("bmdc_verified", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("specialty", sa.String(120), nullable=False, server_default="Internal Medicine"),
        sa.Column("qualifications", sa.String(200), nullable=False, server_default="MBBS"),
        sa.Column("chamber_fee_bdt", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_doctors_tenant_id", "doctors", ["tenant_id"])
    op.create_index("ix_doctors_bmdc_license", "doctors", ["bmdc_license"], unique=True)

    op.create_table(
        "pharmacies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("dgda_license", sa.String(60), nullable=False, unique=True),
        sa.Column("dgda_verified", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("location", sa.String(200), nullable=False, server_default="Dhaka"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_pharmacies_tenant_id", "pharmacies", ["tenant_id"])
    op.create_index("ix_pharmacies_dgda_license", "pharmacies", ["dgda_license"], unique=True)

    op.create_table(
        "consent_tokens",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("patient_id", sa.String(36), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("granted_to_role", sa.String(32), nullable=False),
        sa.Column("granted_to_user_id", sa.String(36), nullable=True),
        sa.Column("granted_to_tenant_id", sa.String(36), nullable=True),
        sa.Column("scope", sa.String(64), nullable=False, server_default="clinical_read_write"),
        sa.Column("purpose", sa.String(200), nullable=False, server_default="Outpatient consultation"),
        sa.Column("otp_code", sa.String(12), nullable=False),
        sa.Column("qr_token", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_consent_tokens_patient_id", "consent_tokens", ["patient_id"])

    op.create_table(
        "drug_catalog",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("dgda_code", sa.String(40), nullable=False, unique=True),
        sa.Column("generic_name", sa.String(140), nullable=False),
        sa.Column("brand_name", sa.String(140), nullable=False),
        sa.Column("drug_class", sa.String(100), nullable=False),
        sa.Column("strength", sa.String(60), nullable=False),
        sa.Column("dosage_form", sa.String(60), nullable=False, server_default="Tablet"),
        sa.Column("unit_price_bdt", sa.Float(), nullable=False, server_default="5.0"),
        sa.Column("manufacturer", sa.String(120), nullable=False, server_default="Square Pharmaceuticals"),
    )
    op.create_index("ix_drug_catalog_dgda_code", "drug_catalog", ["dgda_code"], unique=True)
    op.create_index("ix_drug_catalog_generic_name", "drug_catalog", ["generic_name"])
    op.create_index("ix_drug_catalog_brand_name", "drug_catalog", ["brand_name"])

    op.create_table(
        "icd10_catalog",
        sa.Column("code", sa.String(16), primary_key=True),
        sa.Column("description", sa.String(260), nullable=False),
        sa.Column("category", sa.String(80), nullable=False, server_default="General"),
    )

    op.create_table(
        "encounters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("patient_id", sa.String(36), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("doctor_id", sa.String(36), sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("chief_complaint", sa.String(300), nullable=False),
        sa.Column("soap_subjective_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("soap_objective_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("soap_assessment_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("soap_plan_enc", sa.Text(), nullable=False, server_default=""),
        sa.Column("icd10_code", sa.String(16), nullable=False, server_default=""),
        sa.Column("diagnosis_summary", sa.String(260), nullable=False, server_default=""),
        sa.Column("vitals_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_encounters_tenant_id", "encounters", ["tenant_id"])
    op.create_index("ix_encounters_patient_id", "encounters", ["patient_id"])
    op.create_index("ix_encounters_doctor_id", "encounters", ["doctor_id"])

    op.create_table(
        "prescriptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("rx_number", sa.String(40), nullable=False, unique=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("encounter_id", sa.String(36), sa.ForeignKey("encounters.id"), nullable=False),
        sa.Column("patient_id", sa.String(36), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("doctor_id", sa.String(36), sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("qr_signature", sa.Text(), nullable=False),
        sa.Column("safety_warnings_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_prescriptions_rx_number", "prescriptions", ["rx_number"], unique=True)
    op.create_index("ix_prescriptions_tenant_id", "prescriptions", ["tenant_id"])
    op.create_index("ix_prescriptions_encounter_id", "prescriptions", ["encounter_id"])
    op.create_index("ix_prescriptions_patient_id", "prescriptions", ["patient_id"])

    op.create_table(
        "prescription_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("prescription_id", sa.String(36), sa.ForeignKey("prescriptions.id"), nullable=False),
        sa.Column("dgda_code", sa.String(40), nullable=False, server_default=""),
        sa.Column("generic_name", sa.String(140), nullable=False),
        sa.Column("brand_name", sa.String(140), nullable=False, server_default=""),
        sa.Column("strength", sa.String(60), nullable=False, server_default=""),
        sa.Column("dosage_instruction", sa.String(200), nullable=False, server_default="1+0+1 after meal"),
        sa.Column("duration_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("quantity_prescribed", sa.Integer(), nullable=False, server_default="14"),
        sa.Column("quantity_dispensed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unit_price_bdt", sa.Float(), nullable=False, server_default="5.0"),
    )
    op.create_index("ix_prescription_items_prescription_id", "prescription_items", ["prescription_id"])

    op.create_table(
        "dispense_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("receipt_number", sa.String(40), nullable=False, unique=True),
        sa.Column("prescription_id", sa.String(36), sa.ForeignKey("prescriptions.id"), nullable=False),
        sa.Column("pharmacy_id", sa.String(36), sa.ForeignKey("pharmacies.id"), nullable=False),
        sa.Column("dispensed_by_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("items_json", sa.Text(), nullable=False),
        sa.Column("subtotal_bdt", sa.Float(), nullable=False),
        sa.Column("vat_bdt", sa.Float(), nullable=False),
        sa.Column("total_bdt", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_dispense_records_receipt_number", "dispense_records", ["receipt_number"], unique=True)
    op.create_index("ix_dispense_records_prescription_id", "dispense_records", ["prescription_id"])
    op.create_index("ix_dispense_records_pharmacy_id", "dispense_records", ["pharmacy_id"])

    op.create_table(
        "pharmacy_inventory",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pharmacy_id", sa.String(36), sa.ForeignKey("pharmacies.id"), nullable=False),
        sa.Column("generic_name", sa.String(140), nullable=False),
        sa.Column("strength", sa.String(60), nullable=False),
        sa.Column("stock_qty", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("reorder_level", sa.Integer(), nullable=False, server_default="25"),
        sa.Column("unit_price_bdt", sa.Float(), nullable=False, server_default="5.0"),
        sa.UniqueConstraint("pharmacy_id", "generic_name", "strength", name="uq_pharmacy_drug"),
    )
    op.create_index("ix_pharmacy_inventory_pharmacy_id", "pharmacy_inventory", ["pharmacy_id"])

    op.create_table(
        "lab_orders",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("encounter_id", sa.String(36), sa.ForeignKey("encounters.id"), nullable=False),
        sa.Column("patient_id", sa.String(36), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("test_name", sa.String(160), nullable=False),
        sa.Column("loinc_code", sa.String(32), nullable=False, server_default=""),
        sa.Column("status", sa.String(24), nullable=False, server_default="ordered"),
        sa.Column("result_value", sa.String(120), nullable=False, server_default=""),
        sa.Column("result_unit", sa.String(40), nullable=False, server_default=""),
        sa.Column("reference_range", sa.String(80), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_lab_orders_tenant_id", "lab_orders", ["tenant_id"])
    op.create_index("ix_lab_orders_encounter_id", "lab_orders", ["encounter_id"])
    op.create_index("ix_lab_orders_patient_id", "lab_orders", ["patient_id"])

    op.create_table(
        "ocr_documents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("patient_id", sa.String(36), sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("uploaded_by_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("document_type", sa.String(40), nullable=False, server_default="prescription"),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending_review"),
        sa.Column("extracted_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default="0.88"),
        sa.Column("reviewed_by_user_id", sa.String(36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ocr_documents_patient_id", "ocr_documents", ["patient_id"])

    op.create_table(
        "hospital_audits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("auditor_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("avg_wait_minutes", sa.Float(), nullable=False),
        sa.Column("infection_control_score", sa.Float(), nullable=False),
        sa.Column("prescription_completeness_pct", sa.Float(), nullable=False),
        sa.Column("pdpa_consent_coverage_pct", sa.Float(), nullable=False),
        sa.Column("license_valid", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("composite_score", sa.Float(), nullable=False),
        sa.Column("grade", sa.String(8), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_hospital_audits_tenant_id", "hospital_audits", ["tenant_id"])

    op.create_table(
        "epidemic_outbreaks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("district", sa.String(80), nullable=False),
        sa.Column("division", sa.String(80), nullable=False, server_default="Dhaka"),
        sa.Column("disease", sa.String(120), nullable=False),
        sa.Column("icd10_code", sa.String(16), nullable=False, server_default="A90"),
        sa.Column("case_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("severity", sa.String(20), nullable=False, server_default="moderate"),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_epidemic_outbreaks_district", "epidemic_outbreaks", ["district"])

    op.create_table(
        "audit_events",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("timestamp_iso", sa.String(40), nullable=False),
        sa.Column("tenant_id", sa.String(36), nullable=True),
        sa.Column("actor_id", sa.String(36), nullable=True),
        sa.Column("actor_role", sa.String(32), nullable=True),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("resource_type", sa.String(60), nullable=False),
        sa.Column("resource_id", sa.String(64), nullable=True),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("event_hash", sa.String(64), nullable=False, unique=True),
    )
    op.create_index("ix_audit_events_action", "audit_events", ["action"])


def downgrade() -> None:
    for table in (
        "audit_events",
        "epidemic_outbreaks",
        "hospital_audits",
        "ocr_documents",
        "lab_orders",
        "pharmacy_inventory",
        "dispense_records",
        "prescription_items",
        "prescriptions",
        "encounters",
        "icd10_catalog",
        "drug_catalog",
        "consent_tokens",
        "pharmacies",
        "doctors",
        "patients",
        "refresh_tokens",
        "users",
        "tenants",
    ):
        op.drop_table(table)
