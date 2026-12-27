from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["CHCS_ENV"] = "test"
TEST_DB = Path(__file__).resolve().parent / "test_chcs_v2.db"
for p in (TEST_DB, Path(str(TEST_DB) + "-wal"), Path(str(TEST_DB) + "-shm")):
    if p.exists():
        p.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.database import Base
from app.core.rate_limit import rate_store
from app.core.totp import current_totp
from app.main import app
from app.models.entities import User
from app.seeds.seed_data import seed_database


@pytest.fixture(scope="module")
def client():
    rate_store.reset()
    with TestClient(app) as c:
        yield c
    for p in (TEST_DB, Path(str(TEST_DB) + "-wal"), Path(str(TEST_DB) + "-shm")):
        if p.exists():
            p.unlink()


def _login(client: TestClient, email: str, password: str = "ChcsV2!2026", totp_code: str | None = None) -> dict:
    payload: dict[str, str] = {"email": email, "password": password}
    if totp_code:
        payload["totp_code"] = totp_code
    r = client.post("/api/v1/auth/login", json=payload)
    assert r.status_code == 200, r.text
    data = r.json()
    return {
        "Authorization": f"Bearer {data['access_token']}",
        "_refresh": data["refresh_token"],
        "_user": data["user"],
    }


def _auth_header(tok_bundle: dict) -> dict:
    return {"Authorization": tok_bundle["Authorization"]}


def test_health_overview_and_analytics_auth(client: TestClient):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200

    ov = client.get("/api/v1/analytics/overview")
    assert ov.status_code == 200
    body = ov.json()
    assert body["patients"] >= 6
    assert body["encryption_standard"] == "AES-256-GCM"

    # Facilities and outbreaks must require authentication
    assert client.get("/api/v1/analytics/facilities").status_code == 401
    assert client.get("/api/v1/analytics/outbreaks").status_code == 401

    reg = _login(client, "regulator@chcs.bd")
    assert client.get("/api/v1/analytics/facilities", headers=_auth_header(reg)).status_code == 200
    assert client.get("/api/v1/analytics/outbreaks", headers=_auth_header(reg)).status_code == 200


def test_rbac_blocks_unauthenticated_and_wrong_role(client: TestClient):
    assert client.get("/api/v1/patients/me").status_code == 401
    assert client.get("/api/v1/pharmacy/prescriptions").status_code == 401
    assert client.get("/api/v1/audit/events").status_code == 401
    assert client.post("/api/v1/clinical/encounters", json={}).status_code == 401

    pat = _login(client, "patient@chcs.bd")
    assert client.get("/api/v1/audit/events", headers=_auth_header(pat)).status_code == 403
    assert client.get("/api/v1/pharmacy/inventory", headers=_auth_header(pat)).status_code == 403


def test_field_encryption_and_patient_timeline(client: TestClient):
    pat = _login(client, "patient@chcs.bd")
    me = client.get("/api/v1/patients/me", headers=_auth_header(pat))
    assert me.status_code == 200
    pdata = me.json()
    assert pdata["encrypted_at_rest"] is True
    assert pdata["uhid"] == "BD-UHID-000101"

    tl = client.get(f"/api/v1/patients/{pdata['id']}/timeline", headers=_auth_header(pat))
    assert tl.status_code == 200
    assert len(tl.json()["encounters"]) >= 1
    assert len(tl.json()["prescriptions"]) >= 1


def test_consent_enforcement_otp_redemption_and_no_otp_leakage(client: TestClient):
    # Register a fresh patient who has NOT granted consent to any doctor or hospital
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "consent.patient@chcs.bd",
            "password": "PatientPass!2026",
            "full_name": "Consent Test Patient",
            "role": "patient",
            "identity_number": "1994010199887",
        },
    )
    assert reg_res.status_code == 201, reg_res.text
    new_pat_token = {"Authorization": f"Bearer {reg_res.json()['access_token']}"}
    new_pid = reg_res.json()["user"]["profile_id"]

    doc = _login(client, "doctor@chcs.bd")
    hosp = _login(client, "hospital@chcs.bd")
    ph = _login(client, "pharmacy@chcs.bd")
    reg = _login(client, "regulator@chcs.bd")

    # 1. Without consent, doctor and hospital_admin MUST be blocked (403)
    assert client.get(f"/api/v1/patients/{new_pid}/timeline", headers=_auth_header(doc)).status_code == 403
    assert client.get(f"/api/v1/patients/{new_pid}/timeline", headers=_auth_header(hosp)).status_code == 403
    assert client.get(f"/api/v1/fhir/r4/Patient/{new_pid}", headers=_auth_header(doc)).status_code == 403
    assert (
        client.patch(
            f"/api/v1/patients/{new_pid}/allergies",
            headers=_auth_header(doc),
            json={"allergies": ["Sulfa"]},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/clinical/encounters",
            headers=_auth_header(doc),
            json={"patient_id": new_pid, "chief_complaint": "Headache"},
        ).status_code
        == 403
    )

    # 2. Patient creates a pending consent token
    created = client.post(
        "/api/v1/consents",
        headers=new_pat_token,
        json={"granted_to_role": "doctor", "purpose": "Initial consult", "duration_hours": 12},
    )
    assert created.status_code == 201
    cdata = created.json()
    assert cdata["status"] == "pending"
    assert len(cdata["otp_code"]) == 6
    assert cdata["qr_token"].startswith("CHCS2.")
    cid = cdata["id"]
    otp = cdata["otp_code"]

    # 3. Non-patient roles MUST NEVER see pending consents or any otp_code / qr_token
    for role_tok in (doc, hosp, ph, reg):
        res = client.get("/api/v1/consents", headers=_auth_header(role_tok))
        assert res.status_code == 200
        for item in res.json()["consents"]:
            assert "otp_code" not in item
            assert "qr_token" not in item
            if role_tok is not reg:
                assert item["status"] == "active"
                assert item["id"] != cid

    # 4. Doctor redeems the OTP -> consent becomes active
    redeemed = client.post(
        "/api/v1/consents/redeem",
        headers=_auth_header(doc),
        json={"patient_id": new_pid, "otp_code": otp},
    )
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["status"] == "active"
    assert "otp_code" not in redeemed.json()

    # 5. Doctor now has access to timeline, FHIR, and allergies
    assert client.get(f"/api/v1/patients/{new_pid}/timeline", headers=_auth_header(doc)).status_code == 200
    assert client.get(f"/api/v1/fhir/r4/Patient/{new_pid}", headers=_auth_header(doc)).status_code == 200
    assert (
        client.patch(
            f"/api/v1/patients/{new_pid}/allergies",
            headers=_auth_header(doc),
            json={"allergies": ["Sulfa"]},
        ).status_code
        == 200
    )

    # 6. Patient revokes consent -> doctor is immediately blocked again (403)
    rev = client.post(f"/api/v1/consents/{cid}/revoke", headers=new_pat_token)
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"
    assert client.get(f"/api/v1/patients/{new_pid}/timeline", headers=_auth_header(doc)).status_code == 403


def test_production_seed_guard(monkeypatch, tmp_path):
    prod_db = tmp_path / "prod_guard.db"
    eng = create_engine(f"sqlite:///{prod_db}", future=True)
    Base.metadata.create_all(bind=eng)
    LocalSess = sessionmaker(bind=eng)

    monkeypatch.setenv("CHCS_ENV", "production")
    monkeypatch.setenv("CHCS_JWT_SECRET", "prod-test-jwt-secret-value-32chars")
    monkeypatch.setenv("CHCS_FIELD_ENCRYPTION_KEY", "prod-test-enc-key-value-32chars")
    monkeypatch.setenv("CHCS_QR_SIGNING_SECRET", "prod-test-qr-secret-value-32chars")
    monkeypatch.setenv("CHCS_ENABLE_SANDBOX_DEMO", "false")
    get_settings.cache_clear()
    try:
        with LocalSess() as db:
            seeded = seed_database(db)
            assert seeded is False
            assert db.execute(select(User)).scalars().all() == []
    finally:
        monkeypatch.setenv("CHCS_ENV", "test")
        monkeypatch.delenv("CHCS_ENABLE_SANDBOX_DEMO", raising=False)
        get_settings.cache_clear()


def test_identity_resolver_simulated_honesty_and_licensing(client: TestClient):
    doc = _login(client, "doctor@chcs.bd")
    r = client.post("/api/v1/identity/verify", json={"raw_identifier": "nid 1988102938475"}, headers=_auth_header(doc))
    assert r.status_code == 200
    body = r.json()
    assert body["identity_type"] == "nid"
    assert body["found_in_chcs"] is True
    assert body["porichoy"]["simulated"] is True
    assert body["porichoy"]["live_verified"] is False
    assert body["porichoy"]["format_valid"] is True

    bmdc = client.get("/api/v1/identity/bmdc/BMDC-10293", headers=_auth_header(doc))
    assert bmdc.status_code == 200
    assert bmdc.json()["verified"] is True

    dgda = client.get("/api/v1/identity/dgda/DGDA-NBR-20039485", headers=_auth_header(doc))
    assert dgda.status_code == 200
    assert dgda.json()["verified"] is True


def test_clinical_safety_blocks_penicillin_allergy_and_ddi(client: TestClient):
    doc = _login(client, "doctor@chcs.bd")
    pat = _login(client, "patient@chcs.bd")
    pid = pat["_user"]["profile_id"]

    # Seeded patient BD-UHID-000101 has active consent to doctor@chcs.bd and Penicillin allergy
    bad = client.post(
        "/api/v1/clinical/encounters",
        headers=_auth_header(doc),
        json={
            "patient_id": pid,
            "chief_complaint": "Throat pain",
            "icd10_code": "J06.9",
            "prescriptions": [{"generic_name": "Amoxicillin", "strength": "500mg", "quantity_prescribed": 10}],
            "override_safety_warnings": False,
        },
    )
    assert bad.status_code == 422
    warnings = bad.json()["detail"]["safety_warnings"]
    assert any(w["type"] == "ALLERGY_CONFLICT" for w in warnings)

    ddi = client.post(
        "/api/v1/clinical/safety-check",
        headers=_auth_header(doc),
        json={
            "patient_id": pid,
            "items": [{"generic_name": "Warfarin"}, {"generic_name": "Aspirin"}],
        },
    )
    assert ddi.status_code == 200
    assert any(w["type"] == "DRUG_INTERACTION" for w in ddi.json()["warnings"])


def test_zero_knowledge_pharmacy_signed_qr_and_scoped_history(client: TestClient):
    ph = _login(client, "pharmacy@chcs.bd")
    pat = _login(client, "patient@chcs.bd")
    pid = pat["_user"]["profile_id"]

    # 1. Raw rx_number without signed qr_token MUST be rejected
    assert client.get("/api/v1/pharmacy/lookup", params={"rx_number": "RX-20261224-DEMO01"}, headers=_auth_header(ph)).status_code == 400
    assert client.get("/api/v1/pharmacy/lookup", params={"qr_token": "CHCS2.tampered.sig"}, headers=_auth_header(ph)).status_code == 400

    # 2. Before dispensing, pharmacy history must NOT list unscoped prescriptions
    before_list = client.get("/api/v1/pharmacy/prescriptions", headers=_auth_header(ph))
    assert before_list.status_code == 200
    assert before_list.json()["prescriptions"] == []

    # 3. Get the valid signed QR token from the patient's own timeline
    tl = client.get(f"/api/v1/patients/{pid}/timeline", headers=_auth_header(pat)).json()
    qr_sig = tl["prescriptions"][0]["qr_signature"]

    r = client.get("/api/v1/pharmacy/lookup", params={"qr_token": qr_sig}, headers=_auth_header(ph))
    assert r.status_code == 200
    body = r.json()
    for forbidden in ("diagnosis_summary", "icd10_code", "soap_subjective", "soap_objective", "soap_assessment", "soap_plan"):
        assert forbidden not in body
    assert "ZERO_KNOWLEDGE_SILO_ACTIVE" in body["privacy_notice"]

    item = body["items"][0]
    disp = client.post(
        "/api/v1/pharmacy/dispense",
        headers=_auth_header(ph),
        json={
            "qr_token": qr_sig,
            "items": [{"prescription_item_id": item["id"], "quantity": 5}],
        },
    )
    assert disp.status_code == 201
    receipt = disp.json()
    assert receipt["rx_status"] == "partial"
    assert receipt["vat_5pct_bdt"] > 0
    assert receipt["total_bdt"] > receipt["subtotal_bdt"]

    # 4. After dispensing, pharmacy history includes only what this pharmacy dispensed
    after_list = client.get("/api/v1/pharmacy/prescriptions", headers=_auth_header(ph))
    assert after_list.status_code == 200
    assert len(after_list.json()["prescriptions"]) == 1
    assert after_list.json()["prescriptions"][0]["rx_number"] == body["rx_number"]


def test_login_lockout_and_totp_mfa(client: TestClient):
    # Register a dedicated account for lockout + MFA verification
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "security.check@chcs.bd",
            "password": "StrongPassword!2026",
            "full_name": "Security Check User",
            "role": "patient",
            "identity_number": "1996050512345",
        },
    )
    assert reg_res.status_code == 201
    auth_hdr = {"Authorization": f"Bearer {reg_res.json()['access_token']}"}

    # Enable real TOTP MFA
    setup = client.post("/api/v1/auth/mfa/setup", headers=auth_hdr)
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    confirm = client.post(
        "/api/v1/auth/mfa/confirm",
        headers=auth_hdr,
        json={"totp_code": current_totp(secret)},
    )
    assert confirm.status_code == 200
    assert confirm.json()["mfa_enabled"] is True

    # Login without TOTP fails (401); login with valid TOTP succeeds (200)
    no_totp = client.post(
        "/api/v1/auth/login",
        json={"email": "security.check@chcs.bd", "password": "StrongPassword!2026"},
    )
    assert no_totp.status_code == 401
    ok_totp = client.post(
        "/api/v1/auth/login",
        json={
            "email": "security.check@chcs.bd",
            "password": "StrongPassword!2026",
            "totp_code": current_totp(secret),
        },
    )
    assert ok_totp.status_code == 200

    # Trigger login lockout after 5 bad passwords
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": "lockout.target@chcs.bd", "password": "wrongpassword"},
        )
        assert r.status_code == 401
    locked = client.post(
        "/api/v1/auth/login",
        json={"email": "lockout.target@chcs.bd", "password": "wrongpassword"},
    )
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers


def test_fhir_r4_endpoints(client: TestClient):
    meta = client.get("/api/v1/fhir/r4/metadata")
    assert meta.status_code == 200
    assert meta.json()["resourceType"] == "CapabilityStatement"
    assert meta.json()["fhirVersion"] == "4.0.1"

    pat = _login(client, "patient@chcs.bd")
    pid = pat["_user"]["profile_id"]
    fp = client.get(f"/api/v1/fhir/r4/Patient/{pid}", headers=_auth_header(pat))
    assert fp.status_code == 200
    assert fp.json()["resourceType"] == "Patient"

    mr = client.get(f"/api/v1/fhir/r4/MedicationRequest?patient={pid}", headers=_auth_header(pat))
    assert mr.status_code == 200
    assert mr.json()["resourceType"] == "Bundle"
    assert mr.json()["total"] >= 1


def test_ocr_validation_and_hitl_workflow(client: TestClient):
    pat = _login(client, "patient@chcs.bd")
    pid = pat["_user"]["profile_id"]

    # Reject disallowed extension
    bad_ext = client.post(
        "/api/v1/ocr/upload",
        headers=_auth_header(pat),
        data={"patient_id": pid, "document_type": "lab_report"},
        files={"file": ("malware.exe", b"MZ-bytes", "application/octet-stream")},
    )
    assert bad_ext.status_code == 400

    # Reject empty upload
    empty = client.post(
        "/api/v1/ocr/upload",
        headers=_auth_header(pat),
        data={"patient_id": pid, "document_type": "lab_report"},
        files={"file": ("empty.jpg", b"", "image/jpeg")},
    )
    assert empty.status_code == 400

    # Valid upload returns simulated=True clearly
    up = client.post(
        "/api/v1/ocr/upload",
        headers=_auth_header(pat),
        data={"patient_id": pid, "document_type": "lab_report"},
        files={"file": ("cbc_lab_report.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert up.status_code == 201
    assert up.json()["status"] == "pending_review"
    assert up.json()["simulated"] is True
    assert up.json()["extracted"]["simulated"] is True

    doc_id = up.json()["id"]
    rev = client.post(f"/api/v1/ocr/{doc_id}/review", headers=_auth_header(pat), json={"decision": "confirmed"})
    assert rev.status_code == 200
    assert rev.json()["status"] == "confirmed"


def test_audit_hash_chain_integrity(client: TestClient):
    reg = _login(client, "regulator@chcs.bd")
    ver = client.get("/api/v1/audit/verify", headers=_auth_header(reg))
    assert ver.status_code == 200
    data = ver.json()
    assert data["valid"] is True
    assert data["checked_events"] >= 5
