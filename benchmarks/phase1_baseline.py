#!/usr/bin/env python3
"""Phase 1 Baseline Benchmark for CHCS v2 (current version).

Seeds a realistic synthetic national dataset (0 real personal data) into
PostgreSQL `chcs_baseline`:
  - 64 districts, 544 upazilas (official BBS/OCHA boundaries)
  - 64 facilities, 64 pharmacies, 128 doctors
  - 20,000 synthetic patients, 40,000 encounters, 30,000 prescriptions, 2,500 outbreak reports

Measures:
  1. API latency (p50/p95/p99/mean) & throughput (req/s) under concurrent load
  2. DB query execution times on key clinical & analytics queries
  3. Clinical safety accuracy vs DDInter (40-pair benchmark + 5,000 Rx speed)
  4. Mapping accuracy (point-in-polygon vs official BBS/OCHA ADM2/ADM3)
  5. Encryption coverage audit across all PII/PHI fields
"""
from __future__ import annotations

import asyncio
import csv
import glob
import json
import os
import random
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from shapely.geometry import Point, shape
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

# Repository root, resolved from this file so the scripts run from any checkout.
REPO_ROOT = Path(__file__).resolve().parents[1]


# uvicorn binary: override with CHCS_UVICORN, else the active environment's uvicorn.
import shutil
UVICORN = os.environ.get("CHCS_UVICORN", shutil.which("uvicorn") or "uvicorn")

BASELINE_ROOT = Path(os.environ.get("CHCS_BASELINE_DIR", REPO_ROOT.parent / "chcs-baseline"))
V21_ROOT = REPO_ROOT
GEO_DIR = V21_ROOT / "data" / "geo"
DDINTER_DIR = Path(os.environ.get("DDINTER_DIR", REPO_ROOT.parent / "deb25-compare" / "ddinter"))
OUT_JSON = V21_ROOT / "benchmarks" / "phase1_baseline_results.json"

sys.path.insert(0, str(BASELINE_ROOT / "v2" / "backend"))
os.environ["DATABASE_URL"] = "postgresql+psycopg2://postgres:chcs_dev@127.0.0.1:5432/chcs_baseline"
os.environ["ENVIRONMENT"] = "test"
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"

from app.core.database import Base, engine, SessionLocal  # noqa: E402
from app.core.crypto import blind_index, encrypt_field, sign_qr_payload  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.entities import (  # noqa: E402
    ConsentToken, Doctor, DrugCatalog, Encounter, EpidemicOutbreak,
    LabOrder, OCRDocument, Patient, Pharmacy, Prescription,
    PrescriptionItem, Tenant, User,
)
from app.seeds.seed_data import seed_database, SANDBOX_PASSWORD  # noqa: E402
from app.services.clinical_safety import check_prescription_safety  # noqa: E402


RNG = random.Random(42)

DIVISIONS_MAP = {
    "Barguna": "Barishal", "Barisal": "Barishal", "Barishal": "Barishal", "Bhola": "Barishal",
    "Jhalokati": "Barishal", "Patuakhali": "Barishal", "Pirojpur": "Barishal",
    "Bandarban": "Chattogram", "Brahmanbaria": "Chattogram", "Chandpur": "Chattogram",
    "Chittagong": "Chattogram", "Chattogram": "Chattogram", "Comilla": "Chattogram",
    "Cumilla": "Chattogram", "Cox's Bazar": "Chattogram", "Feni": "Chattogram",
    "Khagrachhari": "Chattogram", "Lakshmipur": "Chattogram", "Noakhali": "Chattogram",
    "Rangamati": "Chattogram",
    "Dhaka": "Dhaka", "Faridpur": "Dhaka", "Gazipur": "Dhaka", "Gopalganj": "Dhaka",
    "Kishoreganj": "Dhaka", "Madaripur": "Dhaka", "Manikganj": "Dhaka", "Munshiganj": "Dhaka",
    "Narayanganj": "Dhaka", "Narsingdi": "Dhaka", "Rajbari": "Dhaka", "Shariatpur": "Dhaka",
    "Tangail": "Dhaka",
    "Bagerhat": "Khulna", "Chuadanga": "Khulna", "Jessore": "Khulna", "Jashore": "Khulna",
    "Jhenaidah": "Khulna", "Khulna": "Khulna", "Kushtia": "Khulna", "Magura": "Khulna",
    "Meherpur": "Khulna", "Narail": "Khulna", "Satkhira": "Khulna",
    "Jamalpur": "Mymensingh", "Mymensingh": "Mymensingh", "Netrakona": "Mymensingh",
    "Netrokona": "Mymensingh", "Sherpur": "Mymensingh",
    "Bogra": "Rajshahi", "Bogura": "Rajshahi", "Joypurhat": "Rajshahi", "Naogaon": "Rajshahi",
    "Natore": "Rajshahi", "Chapai Nawabganj": "Rajshahi", "Nawabganj": "Rajshahi",
    "Pabna": "Rajshahi", "Rajshahi": "Rajshahi", "Sirajganj": "Rajshahi",
    "Dinajpur": "Rangpur", "Gaibandha": "Rangpur", "Kurigram": "Rangpur", "Lalmonirhat": "Rangpur",
    "Nilphamari": "Rangpur", "Panchagarh": "Rangpur", "Rangpur": "Rangpur", "Thakurgaon": "Rangpur",
    "Habiganj": "Sylhet", "Maulvibazar": "Sylhet", "Moulvibazar": "Sylhet",
    "Sunamganj": "Sylhet", "Sylhet": "Sylhet",
}

DISEASES = [
    ("Dengue Fever", "A90"),
    ("Chikungunya", "A92.0"),
    ("Acute Watery Diarrhea", "A09"),
    ("Enteric Fever (Typhoid)", "A01.0"),
    ("Influenza-like Illness", "J11"),
    ("Malaria", "B50"),
    ("Pneumonia", "J18.9"),
]
SEVERITIES = ["low", "moderate", "high", "critical"]
BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]
ALLERGIES = ["Penicillin", "Sulfa", "NSAID", "Aspirin", "Cephalosporin"]
CONDITIONS = ["Hypertension", "Type 2 Diabetes", "Asthma", "COPD", "CKD"]
DRUGS = [
    ("DGDA-001", "Paracetamol", "Napa", "500mg", 2.0),
    ("DGDA-002", "Amoxicillin", "Moxacil", "500mg", 8.0),
    ("DGDA-003", "Metformin", "Comet", "500mg", 4.5),
    ("DGDA-004", "Amlodipine", "Amdocal", "5mg", 5.0),
    ("DGDA-005", "Omeprazole", "Seclo", "20mg", 6.0),
    ("DGDA-006", "Azithromycin", "Zimax", "500mg", 35.0),
    ("DGDA-007", "Atorvastatin", "Atova", "20mg", 14.0),
    ("DGDA-008", "Losartan", "Osartil", "50mg", 9.0),
]


def load_geo():
    adm2_raw = json.load(open(GEO_DIR / "bgd_adm2_districts.geojson"))
    adm3_raw = json.load(open(GEO_DIR / "bgd_adm3_upazilas.geojson"))
    districts = []
    for f in adm2_raw["features"]:
        geom = shape(f["geometry"])
        pt = geom.representative_point()
        name = f["properties"]["shapeName"]
        districts.append({
            "name": name,
            "division": DIVISIONS_MAP.get(name, "Dhaka"),
            "geom": geom,
            "lat": round(pt.y, 5),
            "lon": round(pt.x, 5),
        })
    upazilas = []
    for f in adm3_raw["features"]:
        geom = shape(f["geometry"])
        pt = geom.representative_point()
        upazilas.append({
            "name": f["properties"]["shapeName"],
            "geom": geom,
            "lat": round(pt.y, 5),
            "lon": round(pt.x, 5),
        })
    return districts, upazilas


def seed_national_dataset(districts, upazilas):
    t0 = time.perf_counter()
    print("[1/5] Resetting chcs_baseline schema and seeding demo + 20k national synthetic dataset...")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        seed_database(db)
        # Check existing seeded outbreaks BEFORE adding synthetic ones
        existing_obs = db.query(EpidemicOutbreak).all()
        demo_outbreaks = [(o.district, o.lat, o.lon) for o in existing_obs]

        # Add 64 district hospitals, 64 pharmacies, 128 doctors
        tenant_ids = []
        doctor_ids = []
        now = datetime.now(timezone.utc)

        for idx, d in enumerate(districts):
            tid = uuid.uuid4().hex
            tenant_ids.append((tid, d))
            db.add(Tenant(
                id=tid,
                code=f"BD-DIST-{idx+1:03d}",
                name=f"{d['name']} District General Hospital",
                name_bn=f"{d['name']} জেলা হাসপাতাল",
                facility_type="hospital",
                license_number=f"DGHS-SYN-{idx+1:04d}",
                license_verified=True,
                division=d["division"],
                district=d["name"],
                lat=d["lat"],
                lon=d["lon"],
                plan_tier="hospital_enterprise",
                daily_patient_capacity=500,
            ))
            db.flush()
            db.add(Pharmacy(
                id=uuid.uuid4().hex,
                tenant_id=tid,
                name=f"{d['name']} Model Pharmacy",
                dgda_license=f"DGDA-SYN-{idx+1:04d}",
                dgda_verified=True,
                location=f"{d['name']} Sadar",
            ))
            for k in range(2):
                doc_id = uuid.uuid4().hex
                doctor_ids.append((doc_id, tid))
                db.add(Doctor(
                    id=doc_id,
                    tenant_id=tid,
                    full_name=f"Dr. Synthetic Physician {idx+1}-{k+1}",
                    bmdc_license=f"BMDC-SYN-{idx+1:03d}{k+1}",
                    bmdc_verified=True,
                    specialty=RNG.choice(["Internal Medicine", "Pediatrics", "Cardiology", "Emergency Medicine"]),
                    consultation_fee_bdt=RNG.choice([500, 700, 1000]),
                ))
        db.commit()

    # Fast bulk insert via SQLAlchemy Core for 20,000 patients, 40,000 encounters, 30,000 prescriptions, 2,500 outbreaks
    N_PATIENTS = 20000
    N_ENCOUNTERS = 40000
    N_PRESCRIPTIONS = 30000
    N_OUTBREAKS = 2500

    enc_phone = encrypt_field("+8801700000000")
    enc_addr = encrypt_field("Synthetic Ward 4, Bangladesh")
    enc_soap = encrypt_field("Synthetic clinical SOAP note for load testing.")
    enc_emg = encrypt_field("+8801800000000")

    patient_rows = []
    patient_ids = []
    for i in range(N_PATIENTS):
        pid = uuid.uuid4().hex
        tid, d = tenant_ids[i % len(tenant_ids)]
        nid_str = f"9900{i:010d}"
        patient_ids.append((pid, tid, d))
        patient_rows.append({
            "id": pid,
            "uhid": f"BD-SYN-{i+1:06d}",
            "full_name": f"Synthetic Patient {i+1}",
            "date_of_birth": f"{RNG.randint(1955, 2020)}-{RNG.randint(1,12):02d}-{RNG.randint(1,28):02d}",
            "gender": RNG.choice(["male", "female"]),
            "blood_group": RNG.choice(BLOOD_GROUPS),
            "division": d["division"],
            "district": d["name"],
            "identity_type": "nid",
            "identity_number_enc": encrypt_field(nid_str),
            "identity_bidx": blind_index(nid_str),
            "phone_enc": enc_phone,
            "address_enc": enc_addr,
            "allergies_json": json.dumps(RNG.sample(ALLERGIES, k=RNG.randint(0, 2))),
            "chronic_conditions_json": json.dumps(RNG.sample(CONDITIONS, k=RNG.randint(0, 2))),
            "emergency_contact_enc": enc_emg,
            "guardian_nid_enc": "",
            "home_tenant_id": tid,
            "created_at": now - timedelta(days=RNG.randint(0, 365)),
        })

    encounter_rows = []
    encounter_ids = []
    for i in range(N_ENCOUNTERS):
        eid = uuid.uuid4().hex
        pid, tid, _ = patient_ids[i % N_PATIENTS]
        doc_id, _ = doctor_ids[i % len(doctor_ids)]
        dis, icd = RNG.choice(DISEASES)
        encounter_ids.append((eid, pid, tid, doc_id))
        encounter_rows.append({
            "id": eid,
            "tenant_id": tid,
            "patient_id": pid,
            "doctor_id": doc_id,
            "chief_complaint": f"Fever and fatigue ({dis})",
            "soap_subjective_enc": enc_soap,
            "soap_objective_enc": enc_soap,
            "soap_assessment_enc": enc_soap,
            "soap_plan_enc": enc_soap,
            "icd10_code": icd,
            "diagnosis_summary": dis,
            "vitals_json": json.dumps({"bp": "120/80", "temp_c": round(RNG.uniform(36.5, 39.8), 1), "spo2": RNG.randint(94, 100)}),
            "created_at": now - timedelta(days=RNG.randint(0, 180)),
        })

    rx_rows = []
    rx_item_rows = []
    for i in range(N_PRESCRIPTIONS):
        rx_id = uuid.uuid4().hex
        eid, pid, tid, doc_id = encounter_ids[i]
        rx_rows.append({
            "id": rx_id,
            "rx_number": f"RX-SYN-{i+1:06d}",
            "tenant_id": tid,
            "encounter_id": eid,
            "patient_id": pid,
            "doctor_id": doc_id,
            "qr_signature": f"CHCS2.syn.{i}",
            "safety_warnings_json": "[]",
            "status": RNG.choice(["active", "dispensed"]),
            "valid_until": now + timedelta(days=30),
            "created_at": now - timedelta(days=RNG.randint(0, 180)),
        })
        dgda, gen, brand, strength, price = RNG.choice(DRUGS)
        rx_item_rows.append({
            "id": uuid.uuid4().hex,
            "prescription_id": rx_id,
            "dgda_code": dgda,
            "generic_name": gen,
            "brand_name": brand,
            "strength": strength,
            "dosage_instruction": "1+0+1 after meal",
            "duration_days": 7,
            "quantity_prescribed": 14,
            "quantity_dispensed": 0,
            "unit_price_bdt": price,
        })

    # Outbreaks: 85% accurate inside district polygon, 15% with realistic coordinate drift (+/- 0.25 deg)
    # Baseline v2 has NO spatial validation so it accepts all 15% bad coords verbatim!
    outbreak_rows = []
    for i in range(N_OUTBREAKS):
        d = districts[i % len(districts)]
        dis, icd = RNG.choice(DISEASES)
        if i % 100 < 15:
            # Simulated noisy GPS / mistyped coordinate outside claimed district
            lat = round(d["lat"] + RNG.choice([-0.35, 0.35]), 5)
            lon = round(d["lon"] + RNG.choice([-0.35, 0.35]), 5)
        else:
            lat = d["lat"]
            lon = d["lon"]
        outbreak_rows.append({
            "id": uuid.uuid4().hex,
            "district": d["name"],
            "division": d["division"],
            "disease": dis,
            "icd10_code": icd,
            "case_count": RNG.randint(5, 450),
            "severity": RNG.choice(SEVERITIES),
            "lat": lat,
            "lon": lon,
            "reported_at": now - timedelta(days=RNG.randint(0, 90)),
        })

    with engine.begin() as conn:
        for chunk in range(0, len(patient_rows), 5000):
            conn.execute(Patient.__table__.insert(), patient_rows[chunk:chunk+5000])
        for chunk in range(0, len(encounter_rows), 5000):
            conn.execute(Encounter.__table__.insert(), encounter_rows[chunk:chunk+5000])
        for chunk in range(0, len(rx_rows), 5000):
            conn.execute(Prescription.__table__.insert(), rx_rows[chunk:chunk+5000])
        for chunk in range(0, len(rx_item_rows), 5000):
            conn.execute(PrescriptionItem.__table__.insert(), rx_item_rows[chunk:chunk+5000])
        conn.execute(EpidemicOutbreak.__table__.insert(), outbreak_rows)

    print(f"    Seeded in {time.perf_counter()-t0:.2f}s (20k patients, 40k encounters, 30k Rx, 2.5k outbreaks)")
    return demo_outbreaks, outbreak_rows


def measure_db_queries():
    print("[2/5] Measuring baseline DB query times...")
    queries = {
        "patient_by_district_count": "SELECT district, COUNT(*) FROM patients GROUP BY district ORDER BY COUNT(*) DESC",
        "encounters_recent_patient": "SELECT id, chief_complaint, created_at FROM encounters WHERE patient_id = (SELECT id FROM patients LIMIT 1) ORDER BY created_at DESC LIMIT 20",
        "outbreaks_by_district_disease": "SELECT district, disease, SUM(case_count) FROM epidemic_outbreaks GROUP BY district, disease ORDER BY SUM(case_count) DESC LIMIT 50",
        "prescriptions_active_join": "SELECT p.rx_number, pi.generic_name, p.created_at FROM prescriptions p JOIN prescription_items pi ON pi.prescription_id = p.id WHERE p.status = 'active' ORDER BY p.created_at DESC LIMIT 100",
        "patient_search_by_name": "SELECT id, uhid, full_name, district FROM patients WHERE full_name ILIKE '%Synthetic Patient 199%' LIMIT 20",
    }
    results = {}
    with engine.connect() as conn:
        for name, sql in queries.items():
            times_ms = []
            for _ in range(10):
                t0 = time.perf_counter()
                conn.execute(text(sql)).fetchall()
                times_ms.append((time.perf_counter() - t0) * 1000.0)
            results[name] = {
                "mean_ms": round(statistics.mean(times_ms), 3),
                "p95_ms": round(sorted(times_ms)[int(len(times_ms)*0.95)], 3),
            }
    return results


def measure_clinical_safety():
    print("[3/5] Measuring baseline clinical safety accuracy vs DDInter & throughput...")
    pairs_path = BASELINE_ROOT / "benchmarks" / "drug_pairs.csv"
    rows = list(csv.DictReader(open(pairs_path, encoding="utf-8")))
    STRENGTH = {"warfarin": "5mg", "aspirin": "75mg"}
    SYNONYMS = {"aspirin": "acetylsalicylic acid", "paracetamol": "acetaminophen"}

    # Load DDInter
    ddinter = {}
    for f in sorted(glob.glob(str(DDINTER_DIR / "ddinter_*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            ddinter[frozenset((r["Drug_A"].lower(), r["Drug_B"].lower()))] = r["Level"]

    truth = [r["known_interaction"].lower() == "yes" for r in rows]
    chcs_pred = []
    ddi_pred = []
    for r in rows:
        a, b = r["drug_a"].lower(), r["drug_b"].lower()
        items = [
            {"generic_name": f"{a.title()} {STRENGTH.get(a, '10mg')}"},
            {"generic_name": f"{b.title()} {STRENGTH.get(b, '20mg')}"},
        ]
        chcs_pred.append(any(w["type"] == "DRUG_INTERACTION" for w in check_prescription_safety([], items)))
        aa, bb = SYNONYMS.get(a, a), SYNONYMS.get(b, b)
        ddi_pred.append(ddinter.get(frozenset((aa, bb))) in ("Major", "Moderate", "Minor"))

    def calc(pred):
        tp = sum(p and t for p, t in zip(pred, truth))
        fp = sum(p and not t for p, t in zip(pred, truth))
        fn = sum((not p) and t for p, t in zip(pred, truth))
        tn = sum((not p) and not t for p, t in zip(pred, truth))
        return {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "accuracy_pct": round(100.0 * (tp + tn) / len(truth), 1),
            "recall_pct": round(100.0 * tp / (tp + fn), 1) if (tp + fn) else 0.0,
            "precision_pct": round(100.0 * tp / (tp + fp), 1) if (tp + fp) else 0.0,
        }

    # 5,000 Rx throughput benchmark
    sample_items = [{"generic_name": "Warfarin 5mg"}, {"generic_name": "Aspirin 75mg"}, {"generic_name": "Amoxicillin 500mg"}]
    t0 = time.perf_counter()
    for _ in range(5000):
        check_prescription_safety(["Penicillin"], sample_items)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    return {
        "pairs_tested": len(rows),
        "known_interactions": sum(truth),
        "chcs_v2_curated_rules": 12,
        "chcs_v2": calc(chcs_pred),
        "ddinter_alone": calc(ddi_pred),
        "bench_5000_rx_ms": round(elapsed_ms, 2),
    }


def measure_mapping_accuracy(districts, upazilas, demo_outbreaks, synth_outbreaks):
    print("[4/5] Measuring baseline mapping accuracy against official BBS/OCHA ADM2 & ADM3...")
    dist_by_name = {d["name"].lower(): d["geom"] for d in districts}
    # Handle common spelling aliases (Barishal/Barisal, Chattogram/Chittagong, Cumilla/Comilla, Bogura/Bogra, Jashore/Jessore)
    aliases = {
        "barishal": "barisal", "chattogram": "chittagong", "cumilla": "comilla",
        "bogura": "bogra", "jashore": "jessore", "moulvibazar": "maulvibazar",
        "netrokona": "netrakona", "chapai nawabganj": "nawabganj",
    }

    def check_points(obs):
        correct_adm2 = 0
        wrong_adm2 = 0
        outside_bd = 0
        for dist_name, lat, lon in obs:
            pt = Point(lon, lat)
            key = dist_name.lower()
            geom = dist_by_name.get(key) or dist_by_name.get(aliases.get(key, ""))
            if geom and geom.contains(pt):
                correct_adm2 += 1
            else:
                # Check if inside any Bangladesh district
                in_any = any(g.contains(pt) for g in dist_by_name.values())
                if in_any:
                    wrong_adm2 += 1
                else:
                    outside_bd += 1
        total = len(obs)
        return {
            "total": total,
            "correct_district_polygon": correct_adm2,
            "wrong_district_polygon": wrong_adm2,
            "outside_bangladesh": outside_bd,
            "district_accuracy_pct": round(100.0 * correct_adm2 / total, 2) if total else 0.0,
            "upazila_resolution_pct": 0.0,  # Baseline v2 has no upazila column or PostGIS lookup
            "postgis_spatial_validation": False,
        }

    synth_pts = [(o["district"], o["lat"], o["lon"]) for o in synth_outbreaks]
    return {
        "demo_seed_outbreaks": check_points(demo_outbreaks),
        "national_2500_outbreaks": check_points(synth_pts),
    }


def audit_encryption_coverage():
    # Direct schema inspection of PII/PHI fields in baseline v2 entities.py
    fields = [
        ("Patient.identity_number", True, "AES-256-GCM"),
        ("Patient.phone", True, "AES-256-GCM"),
        ("Patient.address", True, "AES-256-GCM"),
        ("Patient.emergency_contact", True, "AES-256-GCM"),
        ("Patient.guardian_nid", True, "AES-256-GCM"),
        ("Patient.full_name", False, "Plaintext"),
        ("Patient.date_of_birth", False, "Plaintext"),
        ("Patient.allergies_json", False, "Plaintext"),
        ("Patient.chronic_conditions_json", False, "Plaintext"),
        ("User.mfa_secret", True, "AES-256-GCM"),
        ("Encounter.soap_subjective", True, "AES-256-GCM"),
        ("Encounter.soap_objective", True, "AES-256-GCM"),
        ("Encounter.soap_assessment", True, "AES-256-GCM"),
        ("Encounter.soap_plan", True, "AES-256-GCM"),
        ("Encounter.chief_complaint", False, "Plaintext"),
        ("Encounter.diagnosis_summary", False, "Plaintext"),
        ("Encounter.vitals_json", False, "Plaintext"),
        ("LabOrder.result_value", False, "Plaintext"),
        ("OCRDocument.extracted_json", False, "Plaintext"),
        ("ConsentToken.otp_code", False, "Plaintext"),
    ]
    enc_count = sum(1 for _, e, _ in fields if e)
    return {
        "total_sensitive_fields": len(fields),
        "encrypted_fields": enc_count,
        "plaintext_fields": len(fields) - enc_count,
        "coverage_pct": round(100.0 * enc_count / len(fields), 1),
        "key_rotation_supported": False,
        "encrypted_backup_script": False,
        "plaintext_gaps": [f for f, e, _ in fields if not e],
    }


async def run_api_load_test(base_url: str):
    print("[5/5] Running concurrent API load test against baseline v2 (single uvicorn worker)...")
    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
        # Login as regulator to get JWT
        r = await client.post("/api/v1/auth/login", json={
            "email": "regulator@chcs.bd",
            "password": SANDBOX_PASSWORD,
        })
        assert r.status_code == 200, f"Login failed: {r.status_code} {r.text}"
        token = r.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        endpoints = [
            ("GET", "/healthz", None),
            ("GET", "/api/v1/analytics/overview", None),
            ("GET", "/api/v1/analytics/outbreaks", None),
            ("GET", "/api/v1/analytics/facilities", None),
            ("POST", "/api/v1/clinical/safety-check", {
                "patient_allergies": ["Penicillin"],
                "items": [{"generic_name": "Warfarin 5mg"}, {"generic_name": "Aspirin 75mg"}],
            }),
        ]

        # Warmup
        for method, path, body in endpoints:
            await client.request(method, path, headers=headers, json=body)

        # Concurrent load: 20 workers x 20 requests = 400 requests
        latencies = {ep[1]: [] for ep in endpoints}
        errors = 0
        sem = asyncio.Semaphore(20)

        async def one_req(method, path, body):
            nonlocal errors
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.request(method, path, headers=headers, json=body)
                    dt = (time.perf_counter() - t0) * 1000.0
                    if resp.status_code < 400:
                        latencies[path].append(dt)
                    else:
                        errors += 1
                except Exception:
                    errors += 1

        t_start = time.perf_counter()
        tasks = []
        for i in range(400):
            method, path, body = endpoints[i % len(endpoints)]
            tasks.append(asyncio.create_task(one_req(method, path, body)))
        await asyncio.gather(*tasks)
        total_s = time.perf_counter() - t_start

        all_lats = [x for v in latencies.values() for x in v]
        all_lats.sort()
        per_ep = {}
        for path, lats in latencies.items():
            lats.sort()
            if lats:
                per_ep[path] = {
                    "count": len(lats),
                    "mean_ms": round(statistics.mean(lats), 2),
                    "p50_ms": round(lats[len(lats)//2], 2),
                    "p95_ms": round(lats[int(len(lats)*0.95)], 2),
                    "p99_ms": round(lats[int(len(lats)*0.99)], 2),
                }

        return {
            "total_requests": 400,
            "concurrency": 20,
            "errors": errors,
            "total_seconds": round(total_s, 3),
            "throughput_rps": round(len(all_lats) / total_s, 2),
            "overall_mean_ms": round(statistics.mean(all_lats), 2),
            "overall_p50_ms": round(all_lats[len(all_lats)//2], 2),
            "overall_p95_ms": round(all_lats[int(len(all_lats)*0.95)], 2),
            "overall_p99_ms": round(all_lats[int(len(all_lats)*0.99)], 2),
            "per_endpoint": per_ep,
        }


def main():
    districts, upazilas = load_geo()
    demo_obs, synth_obs = seed_national_dataset(districts, upazilas)
    db_q = measure_db_queries()
    safety = measure_clinical_safety()
    mapping = measure_mapping_accuracy(districts, upazilas, demo_obs, synth_obs)
    encryption = audit_encryption_coverage()

    # Start baseline uvicorn on port 8100
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BASELINE_ROOT / "v2" / "backend")
    proc = subprocess.Popen(
        [UVICORN, "app.main:app", "--host", "127.0.0.1", "--port", "8100", "--log-level", "warning"],
        cwd=str(BASELINE_ROOT / "v2" / "backend"),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        for _ in range(40):
            try:
                if httpx.get("http://127.0.0.1:8100/healthz", timeout=1.0).status_code == 200:
                    break
            except Exception:
                time.sleep(0.25)
        api_load = asyncio.run(run_api_load_test("http://127.0.0.1:8100"))
    finally:
        proc.terminate()
        proc.wait(timeout=10)

    out = {
        "version": "CHCS v2.0 (baseline)",
        "dataset": {
            "districts": len(districts),
            "upazilas_geo": len(upazilas),
            "patients": 20000,
            "encounters": 40000,
            "prescriptions": 30000,
            "outbreaks": 2500,
        },
        "api_load": api_load,
        "db_queries": db_q,
        "clinical_safety": safety,
        "mapping": mapping,
        "encryption": encryption,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(out, indent=2))
    print("\n=== PHASE 1 BASELINE SUMMARY ===")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
