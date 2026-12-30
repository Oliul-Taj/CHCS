"""Tests for CHCS v2.1 features: ambulance dispatch, consent expiry/revocation,
brand-to-generic drug safety, PostGIS mapping and field encryption."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.core import crypto
from app.core.config import get_settings
from app.core.crypto import decrypt_field, encrypt_field, rotate_ciphertext
from app.services.clinical_safety import check_prescription_safety, resolve_prescription_item
from app.services.geo_service import haversine_km, resolve_point

PG_ONLY = pytest.mark.skipif(
    os.environ.get("CHCS_TEST_BACKEND", "postgres").lower() == "sqlite",
    reason="requires PostgreSQL/PostGIS",
)


def _login(client: TestClient, email: str, password: str = "ChcsV2!2026") -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['access_token']}", "_user": data["user"]}


def _auth(tok: dict) -> dict:
    return {"Authorization": tok["Authorization"]}


def _register_patient(client: TestClient, email: str, nid: str) -> tuple[dict, str]:
    r = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "PatientPass!2026",
            "full_name": "Feature Test Patient",
            "role": "patient",
            "identity_number": nid,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["profile_id"]


# --------------------------------------------------------------------------- ambulances
def test_ambulance_fleet_listing_and_nearest_sort(client: TestClient):
    fleet = client.get("/api/v1/ambulances")
    assert fleet.status_code == 200
    body = fleet.json()
    assert body["count"] >= 10
    assert body["summary"]["available"] >= 1
    for amb in body["ambulances"]:
        # Driver phone numbers are masked in API responses.
        assert "driver_phone" not in amb
        assert amb["driver_phone_masked"].startswith("*")

    near = client.get("/api/v1/ambulances", params={"lat": 23.7515, "lon": 90.3885, "radius_km": 30})
    assert near.status_code == 200
    dists = [a["distance_km"] for a in near.json()["ambulances"]]
    assert dists == sorted(dists)
    assert all(d <= 30 for d in dists)


def test_sos_dispatches_nearest_available_ambulance_and_marks_it_en_route(client: TestClient):
    pat = _login(client, "patient@chcs.bd")
    lat, lon = 23.7515, 90.3885  # Dhaka
    before = client.get("/api/v1/ambulances", params={"status": "available"}).json()["ambulances"]
    assert before
    expected = min(before, key=lambda a: haversine_km(a["lat"], a["lon"], lat, lon))

    sos = client.post(
        "/api/v1/ambulances/sos",
        headers=_auth(pat),
        json={"lat": lat, "lon": lon, "emergency_type": "cardiac_emergency", "severity": "critical"},
    )
    assert sos.status_code == 201, sos.text
    data = sos.json()
    assert data["status"] == "dispatched"
    assert data["dispatched_ambulance"]["call_sign"] == expected["call_sign"]
    assert data["dispatched_ambulance"]["status"] == "en_route"
    assert data["eta_minutes"] > 0
    assert data["distance_km"] >= 0
    assert data["destination_hospital"] is not None

    active = client.get("/api/v1/ambulances/sos/active").json()["sos_events"]
    assert any(s["id"] == data["sos_id"] for s in active)

    # The dispatched unit is no longer available, and a second SOS gets a different unit.
    after = client.get("/api/v1/ambulances", params={"status": "available"}).json()["ambulances"]
    assert expected["call_sign"] not in {a["call_sign"] for a in after}
    sos2 = client.post("/api/v1/ambulances/sos", headers=_auth(pat), json={"lat": lat, "lon": lon})
    assert sos2.status_code == 201
    assert sos2.json()["dispatched_ambulance"]["call_sign"] != expected["call_sign"]

    # Simulation tick moves en-route units closer to their SOS.
    tick = client.post("/api/v1/ambulances/simulate-tick")
    assert tick.status_code == 200
    assert tick.json()["moved"] >= 1


def test_sos_requires_login_and_valid_coordinates(client: TestClient):
    assert client.post("/api/v1/ambulances/sos", json={"lat": 23.75, "lon": 90.39}).status_code == 401
    pat = _login(client, "patient@chcs.bd")
    bad = client.post("/api/v1/ambulances/sos", headers=_auth(pat), json={"lat": 51.5, "lon": -0.12})
    assert bad.status_code == 422


def test_ambulance_location_ping_and_live_websocket(client: TestClient):
    fleet = client.get("/api/v1/ambulances").json()["ambulances"]
    amb = fleet[0]
    with client.websocket_connect("/api/v1/ambulances/ws") as ws:
        hello = ws.receive_json()
        assert hello["event"] == "connected"
        ws.send_text("ping")
        assert ws.receive_json()["event"] == "pong"

        ping = client.post(
            f"/api/v1/ambulances/{amb['id']}/location",
            json={"lat": 23.7806, "lon": 90.4193, "speed_kmh": 35.0},
        )
        assert ping.status_code == 200, ping.text
        assert ping.json()["lat"] == 23.7806
        pushed = ws.receive_json()
        assert pushed["event"] == "ambulance_location"
        assert pushed["data"]["id"] == amb["id"]

    missing = client.post("/api/v1/ambulances/does-not-exist/location", json={"lat": 23.78, "lon": 90.41})
    assert missing.status_code == 404


# --------------------------------------------------------------------------- consent
def _grant(client: TestClient, patient_hdr: dict, **extra) -> dict:
    payload = {"granted_to_role": "doctor", "purpose": "Feature test", "record_types": ["demographics", "encounters", "allergies"]}
    payload.update(extra)
    r = client.post("/api/v1/consents", headers=patient_hdr, json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def test_consent_is_pending_until_otp_redeemed_then_expires(client: TestClient):
    from app.core.database import AuditSessionLocal
    from app.models.entities import ConsentToken

    pat_hdr, pid = _register_patient(client, "expiry.patient@chcs.bd", "1992010155511")
    doc = _login(client, "doctor@chcs.bd")

    granted = _grant(client, pat_hdr, expires_in_minutes=30)
    assert granted["status"] == "pending"
    expires = datetime.fromisoformat(granted["expires_at"])
    created = datetime.fromisoformat(granted["created_at"])
    assert timedelta(minutes=29) <= (expires - created) <= timedelta(minutes=31)

    # Pending consent does not unlock access.
    assert client.get(f"/api/v1/patients/{pid}/timeline", headers=_auth(doc)).status_code == 403

    redeemed = client.post(
        "/api/v1/consents/redeem", headers=_auth(doc), json={"patient_id": pid, "otp_code": granted["otp_code"]}
    )
    assert redeemed.status_code == 200, redeemed.text
    assert redeemed.json()["status"] == "active"
    assert client.get(f"/api/v1/patients/{pid}/timeline", headers=_auth(doc)).status_code == 200

    # Move expiry into the past: access is denied and the token is marked expired.
    with AuditSessionLocal() as adb:
        tok = adb.get(ConsentToken, granted["id"])
        tok.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        adb.commit()
    assert client.get(f"/api/v1/patients/{pid}/timeline", headers=_auth(doc)).status_code == 403
    with AuditSessionLocal() as adb:
        assert adb.get(ConsentToken, granted["id"]).status == "expired"


def test_expired_pending_consent_cannot_be_redeemed(client: TestClient):
    from app.core.database import AuditSessionLocal
    from app.models.entities import ConsentToken

    pat_hdr, pid = _register_patient(client, "expiry.pending@chcs.bd", "1992010155522")
    doc = _login(client, "doctor@chcs.bd")
    granted = _grant(client, pat_hdr, duration_hours=1)  # legacy field still accepted
    with AuditSessionLocal() as adb:
        tok = adb.get(ConsentToken, granted["id"])
        tok.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        adb.commit()
    r = client.post(
        "/api/v1/consents/redeem", headers=_auth(doc), json={"patient_id": pid, "otp_code": granted["otp_code"]}
    )
    assert r.status_code == 410
    assert client.get(f"/api/v1/patients/{pid}/timeline", headers=_auth(doc)).status_code == 403


def test_consent_revocation_full_and_per_record_type(client: TestClient):
    doc = _login(client, "doctor@chcs.bd")

    # Full revocation blocks the doctor again.
    pat_hdr, pid = _register_patient(client, "revoke.full@chcs.bd", "1992010155533")
    granted = _grant(client, pat_hdr)
    assert client.post(
        "/api/v1/consents/redeem", headers=_auth(doc), json={"patient_id": pid, "otp_code": granted["otp_code"]}
    ).status_code == 200
    assert client.get(f"/api/v1/patients/{pid}/timeline", headers=_auth(doc)).status_code == 200
    rev = client.post(f"/api/v1/consents/{granted['id']}/revoke", headers=pat_hdr)
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"
    assert client.get(f"/api/v1/patients/{pid}/timeline", headers=_auth(doc)).status_code == 403
    # A revoked consent cannot be redeemed again.
    again = client.post(
        "/api/v1/consents/redeem", headers=_auth(doc), json={"patient_id": pid, "otp_code": granted["otp_code"]}
    )
    assert again.status_code == 404

    # Another patient cannot revoke someone else's consent.
    other_hdr, _ = _register_patient(client, "revoke.other@chcs.bd", "1992010155544")
    assert client.post(f"/api/v1/consents/{granted['id']}/revoke", headers=other_hdr).status_code == 403

    # Partial revocation of one record type keeps the consent active but narrows it.
    pat2_hdr, pid2 = _register_patient(client, "revoke.partial@chcs.bd", "1992010155555")
    g2 = _grant(client, pat2_hdr)
    assert client.post(
        "/api/v1/consents/redeem", headers=_auth(doc), json={"patient_id": pid2, "otp_code": g2["otp_code"]}
    ).status_code == 200
    part = client.post(
        f"/api/v1/consents/{g2['id']}/revoke", headers=pat2_hdr, json={"record_types": ["encounters"]}
    )
    assert part.status_code == 200
    body = part.json()
    assert body["status"] == "active"
    assert "encounters" in body["revoked_record_types"]
    assert "encounters" not in body["effective_record_types"]
    assert "allergies" in body["effective_record_types"]


# --------------------------------------------------------------------------- drug safety
def test_brand_names_resolve_to_generics_via_dgda_catalog():
    assert resolve_prescription_item({"brand_name": "Napa"})[1] == ["acetaminophen"]
    assert resolve_prescription_item({"generic_name": "Seclo"})[1] == ["omeprazole"]
    assert resolve_prescription_item({"brand_name": "Losapress 25"})[1] == ["losartan"]
    stats_brands = resolve_prescription_item({"generic_name": "Warin", "brand_name": "Warin"})[1]
    assert stats_brands == ["warfarin"]


def test_brand_to_generic_interaction_and_allergy_checks(client: TestClient):
    # Brand + brand resolves to losartan + diclofenac, a known interaction.
    warnings = check_prescription_safety(
        [], [{"brand_name": "Losapress 25", "generic_name": ""}, {"brand_name": "Diclo", "generic_name": ""}]
    )
    assert any(w["type"] == "DRUG_INTERACTION" for w in warnings)

    # Brand written in the generic field (common on handwritten prescriptions).
    warnings = check_prescription_safety([], [{"generic_name": "Warin"}, {"generic_name": "Claricin"}])
    assert any(w["type"] == "DRUG_INTERACTION" for w in warnings)

    # Brand of a penicillin-class antibiotic conflicts with a penicillin allergy.
    warnings = check_prescription_safety(["Penicillin"], [{"generic_name": "Moxacil"}])
    allergy = [w for w in warnings if w["type"] == "ALLERGY_CONFLICT"]
    assert allergy and allergy[0]["resolved_generic"] == "amoxicillin"

    # Unrelated brands raise no interaction.
    warnings = check_prescription_safety([], [{"generic_name": "Napa"}, {"generic_name": "Fexo"}])
    assert not any(w["type"] == "DRUG_INTERACTION" for w in warnings)

    # Same check through the API, using the seeded patient's penicillin allergy.
    doc = _login(client, "doctor@chcs.bd")
    pat = _login(client, "patient@chcs.bd")
    pid = pat["_user"]["profile_id"]
    r = client.post(
        "/api/v1/clinical/safety-check",
        headers=_auth(doc),
        json={"patient_id": pid, "items": [{"generic_name": "Moxacil"}]},
    )
    assert r.status_code == 200, r.text
    assert any(w["type"] == "ALLERGY_CONFLICT" for w in r.json()["warnings"])

    blocked = client.post(
        "/api/v1/clinical/encounters",
        headers=_auth(doc),
        json={
            "patient_id": pid,
            "chief_complaint": "Throat pain",
            "prescriptions": [{"generic_name": "Moxacil", "brand_name": "Moxacil"}],
            "override_safety_warnings": False,
        },
    )
    assert blocked.status_code == 422


def test_dgda_catalog_search_returns_brand_and_generic(client: TestClient):
    r = client.get("/api/v1/clinical/drugs", params={"q": "Napa", "limit": 20})
    assert r.status_code == 200
    body = r.json()
    if body["total"] == 0:
        pytest.skip("DGDA catalog not loaded into drug_catalog table by the sandbox seeder")
    assert any(d["brand_name"].lower().startswith("napa") for d in body["drugs"])


# --------------------------------------------------------------------------- PostGIS mapping
@PG_ONLY
def test_postgis_boundaries_loaded_and_points_resolve(client: TestClient):
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        assert db.execute(text("SELECT COUNT(*) FROM bd_districts")).scalar() == 64
        assert db.execute(text("SELECT COUNT(*) FROM bd_upazilas")).scalar() == 544
        gist = db.execute(
            text("SELECT COUNT(*) FROM pg_indexes WHERE indexname IN ('ix_bd_districts_geom', 'ix_bd_upazilas_geom')")
        ).scalar()
        assert gist == 2

        cases = {
            (23.8103, 90.4125): "Dhaka",
            (22.3569, 91.7832): "Chittagong",
            (24.8949, 91.8687): "Sylhet",
        }
        for (lat, lon), district in cases.items():
            res = resolve_point(db, lat, lon)
            assert res["geo_verified"] is True
            assert res["district"] == district
            assert res["upazila"]

        outside = resolve_point(db, 20.5, 90.0)
        assert outside["geo_verified"] is False
        snapped = resolve_point(db, 20.5, 90.0, claimed_district="Chattogram", snap_if_outside=True)
        assert snapped["geo_snapped"] is True
        assert snapped["district"] == "Chittagong"


@PG_ONLY
def test_sos_location_is_mapped_to_district_and_upazila(client: TestClient):
    pat = _login(client, "patient@chcs.bd")
    sos = client.post("/api/v1/ambulances/sos", headers=_auth(pat), json={"lat": 24.8949, "lon": 91.8687})
    assert sos.status_code == 201, sos.text
    loc = sos.json()["location"]
    assert loc["district"] == "Sylhet"
    assert loc["upazila"] == "Sylhet Sadar"


@PG_ONLY
def test_outbreak_reporting_uses_postgis_district(client: TestClient):
    reg = _login(client, "regulator@chcs.bd")
    r = client.post(
        "/api/v1/analytics/outbreaks",
        headers=_auth(reg),
        json={"disease": "Dengue", "district": "Dhaka", "lat": 22.3569, "lon": 91.7832, "case_count": 3, "severity": "high"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["district"] == "Chittagong"
    assert body["geo_verified"] is True


# --------------------------------------------------------------------------- encryption
def test_encryption_round_trip_and_random_nonce():
    plain = "Rahim Uddin — রহিম উদ্দিন, NID 1995827392819"
    c1 = encrypt_field(plain)
    c2 = encrypt_field(plain)
    assert c1.startswith(f"v2:{get_settings().ACTIVE_ENCRYPTION_KEY_ID}:")
    assert plain not in c1
    assert c1 != c2  # random 96-bit nonce per encryption
    assert decrypt_field(c1) == plain
    assert decrypt_field(c2) == plain
    assert encrypt_field("") == ""
    assert decrypt_field("") == ""


def test_encryption_detects_tampering_and_rotates_keys():
    c = encrypt_field("sensitive")
    parts = c.split(":")
    tampered = ":".join(parts[:3] + [parts[3][:-4] + ("AAAA" if not parts[3].endswith("AAAA") else "BBBB")])
    with pytest.raises(Exception):
        decrypt_field(tampered)

    settings = get_settings()
    original = settings.ACTIVE_ENCRYPTION_KEY_ID
    old_kid = "k1" if original != "k1" else "k2"
    try:
        settings.ACTIVE_ENCRYPTION_KEY_ID = old_kid
        old_ct = encrypt_field("rotate me")
        assert old_ct.startswith(f"v2:{old_kid}:")
        settings.ACTIVE_ENCRYPTION_KEY_ID = original
        assert decrypt_field(old_ct) == "rotate me"  # old key still readable from the key ring
        rotated = rotate_ciphertext(old_ct)
        assert rotated.startswith(f"v2:{original}:")
        assert decrypt_field(rotated) == "rotate me"
    finally:
        settings.ACTIVE_ENCRYPTION_KEY_ID = original
    assert crypto.decrypt_field(c) == "sensitive"


def test_patient_pii_is_encrypted_in_database(client: TestClient):
    from app.core.database import SessionLocal
    from app.models.entities import Patient

    pat = _login(client, "patient@chcs.bd")
    me = client.get("/api/v1/patients/me", headers=_auth(pat)).json()
    with SessionLocal() as db:
        p = db.execute(select(Patient).where(Patient.id == me["id"])).scalar_one()
        assert p.identity_number_enc.startswith("v2:")
        assert p.full_name_enc.startswith("v2:")
        assert decrypt_field(p.full_name_enc) == me["full_name"]
        raw = db.execute(text("SELECT identity_number_enc FROM patients WHERE id = :i"), {"i": me["id"]}).scalar()
        assert decrypt_field(raw) not in ("", None)
        assert raw != decrypt_field(raw)
