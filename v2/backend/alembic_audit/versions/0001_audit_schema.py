"""Audit and consent store schema (v2.1).

Revision ID: 0001_audit_schema
Revises:
Create Date: 2026-12-30

Run against the audit/consent database:
    alembic -n audit upgrade head
    alembic -n audit check

When AUDIT_DATABASE_URL is unset the audit store shares the clinical database; in that
case the legacy v2.0 consent_tokens/audit_events tables already exist and are upgraded
in place (plaintext otp_code is replaced by otp_hash; legacy rows keep an unusable hash
and must be re-issued by patients).
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0001_audit_schema"
down_revision = None
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    existing = _tables()

    if "audit_events" not in existing:
        op.create_table(
            "audit_events",
            sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=False),
            sa.Column("timestamp_iso", sa.String(length=48), nullable=False),
            sa.Column("tenant_id", sa.String(length=36), nullable=True),
            sa.Column("actor_id", sa.String(length=36), nullable=True),
            sa.Column("actor_role", sa.String(length=32), nullable=True),
            sa.Column("action", sa.String(length=80), nullable=False),
            sa.Column("resource_type", sa.String(length=60), nullable=False),
            sa.Column("resource_id", sa.String(length=64), nullable=True),
            sa.Column("ip_address", sa.String(length=64), nullable=True),
            sa.Column("metadata_json", sa.Text(), nullable=False),
            sa.Column("prev_hash", sa.String(length=64), nullable=False),
            sa.Column("event_hash", sa.String(length=64), nullable=False),
            sa.PrimaryKeyConstraint("seq"),
        )
    else:
        with op.batch_alter_table("audit_events") as batch:
            batch.alter_column("seq", existing_type=sa.Integer(), autoincrement=False)
            batch.alter_column("timestamp_iso", existing_type=sa.String(length=40), type_=sa.String(length=48))
    insp = sa.inspect(op.get_bind())
    audit_indexes = {i["name"] for i in insp.get_indexes("audit_events")}
    audit_uniques = {u["name"] for u in insp.get_unique_constraints("audit_events")}
    if "audit_events_event_hash_key" in audit_uniques and "ix_audit_events_event_hash" not in audit_indexes:
        # Legacy v2.0 stored uniqueness as a named constraint; the model declares a unique index.
        with op.batch_alter_table("audit_events") as batch:
            batch.drop_constraint("audit_events_event_hash_key", type_="unique")
    for name, cols, unique in (
        ("ix_audit_events_actor_id", ["actor_id"], False),
        ("ix_audit_events_action", ["action"], False),
        ("ix_audit_events_tenant_id", ["tenant_id"], False),
        ("ix_audit_events_timestamp_iso", ["timestamp_iso"], False),
        ("ix_audit_events_event_hash", ["event_hash"], True),
    ):
        if name not in audit_indexes:
            op.create_index(name, "audit_events", cols, unique=unique)

    if "consent_tokens" not in existing:
        op.create_table(
            "consent_tokens",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("patient_id", sa.String(length=36), nullable=False),
            sa.Column("granted_to_role", sa.String(length=32), nullable=False),
            sa.Column("granted_to_user_id", sa.String(length=36), nullable=True),
            sa.Column("granted_to_tenant_id", sa.String(length=36), nullable=True),
            sa.Column("scope", sa.String(length=80), nullable=False),
            sa.Column("record_types_json", sa.Text(), nullable=False),
            sa.Column("revoked_record_types_json", sa.Text(), nullable=False),
            sa.Column("purpose", sa.String(length=200), nullable=False),
            sa.Column("otp_hash", sa.String(length=64), nullable=False),
            sa.Column("qr_token", sa.Text(), nullable=False),
            sa.Column("sms_fallback_enabled", sa.Boolean(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
    else:
        cols = _columns("consent_tokens")
        fks = sa.inspect(op.get_bind()).get_foreign_keys("consent_tokens")
        with op.batch_alter_table("consent_tokens") as batch:
            for fk in fks:
                if fk.get("name"):
                    batch.drop_constraint(fk["name"], type_="foreignkey")
            batch.alter_column("scope", existing_type=sa.String(length=64), type_=sa.String(length=80))
            if "record_types_json" not in cols:
                batch.add_column(sa.Column(
                    "record_types_json", sa.Text(), nullable=False,
                    server_default='["demographics", "allergies", "encounters", "prescriptions", "lab_results", "ocr_documents"]',
                ))
            if "revoked_record_types_json" not in cols:
                batch.add_column(sa.Column("revoked_record_types_json", sa.Text(), nullable=False, server_default="[]"))
            if "otp_hash" not in cols:
                batch.add_column(sa.Column("otp_hash", sa.String(length=64), nullable=False,
                                           server_default="legacy-plaintext-otp-reissue-required"))
            if "sms_fallback_enabled" not in cols:
                batch.add_column(sa.Column("sms_fallback_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
            if "valid_from" not in cols:
                batch.add_column(sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False,
                                           server_default=sa.text("CURRENT_TIMESTAMP")))
            if "otp_code" in cols:
                batch.drop_column("otp_code")
    consent_indexes = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("consent_tokens")}
    for name, cols in (
        ("ix_consent_tokens_granted_to_user_id", ["granted_to_user_id"]),
        ("ix_consent_tokens_patient_id", ["patient_id"]),
        ("ix_consent_tokens_otp_hash", ["otp_hash"]),
        ("ix_consent_tokens_granted_to_tenant_id", ["granted_to_tenant_id"]),
        ("ix_consent_patient_status_exp", ["patient_id", "status", "expires_at"]),
        ("ix_consent_tokens_status", ["status"]),
    ):
        if name not in consent_indexes:
            op.create_index(name, "consent_tokens", cols, unique=False)


def downgrade() -> None:
    op.drop_table("consent_tokens")
    op.drop_table("audit_events")
