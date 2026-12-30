from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit_event
from app.core.config import get_settings
from app.core.crypto import blind_index, encrypt_field, hash_otp, sign_qr_payload
from app.core.database import AuditSessionLocal
from app.core.security import hash_password
from app.models.entities import (
    Ambulance,
    ConsentToken,
    Doctor,
    DrugCatalog,
    EmergencySOS,
    Encounter,
    EpidemicOutbreak,
    HospitalAudit,
    ICD10Catalog,
    LabOrder,
    OCRDocument,
    Patient,
    Pharmacy,
    PharmacyInventory,
    Prescription,
    PrescriptionItem,
    Tenant,
    User,
)
from app.services.grading import compute_hospital_grade

SANDBOX_PASSWORD = "ChcsV2!2026"


def seed_database(db: Session) -> bool:
    """Idempotent sandbox seeder. Strictly disabled outside development/test."""
    settings = get_settings()
    if not settings.is_local_dev_or_test or not settings.ENABLE_SANDBOX_DEMO:
        return False
    if db.execute(select(Tenant)).scalars().first():
        return False

    # 1. Multi-tenant facilities (real Bangladesh hospitals & clinics)
    tenants_data = [
        ("DMCH-01", "Dhaka Medical College Hospital", "ঢাকা মেডিকেল কলেজ হাসপাতাল", "hospital", "DGHS-MH-30192", "Dhaka", "Dhaka", 23.7261, 90.3890, "hospital_enterprise", 2500),
        ("MMCH-01", "Mymensingh Medical College Hospital", "ময়মনসিংহ মেডিকেল কলেজ হাসপাতাল", "hospital", "DGHS-MH-10293", "Mymensingh", "Mymensingh", 24.7466, 90.4070, "hospital_enterprise", 1200),
        ("RMCH-01", "Rajshahi Medical College Hospital", "রাজশাহী মেডিকেল কলেজ হাসপাতাল", "hospital", "DGHS-MH-20384", "Rajshahi", "Rajshahi", 24.3636, 88.6241, "hospital_enterprise", 980),
        ("CMCH-01", "Chattogram Medical College Hospital", "চট্টগ্রাম মেডিকেল কলেজ হাসপাতাল", "hospital", "DGHS-MH-40293", "Chattogram", "Chattogram", 22.3675, 91.7996, "hospital_enterprise", 1100),
        ("SOMCH-01", "Sylhet MAG Osmani Medical College", "সিলেট এমএজি ওসমানী মেডিকেল কলেজ", "hospital", "DGHS-MH-50184", "Sylhet", "Sylhet", 24.8949, 91.8687, "hospital_enterprise", 750),
        ("PRAV-DHK", "Evercare & Banani Private Clinic Network", "বনানী প্রাইভেট ক্লিনিক নেটওয়ার্ক", "clinic", "DGHS-PRV-88412", "Dhaka", "Dhaka", 23.7937, 90.4066, "clinic_pro", 420),
        ("LAZZ-DHK", "Lazz Pharma Dhaka (Banani)", "লাজ ফার্মা ঢাকা (বনানী)", "pharmacy", "DGDA-NBR-20039485", "Dhaka", "Dhaka", 23.7945, 90.4050, "pharmacy_pos", 600),
        ("DGHS-REG", "DGHS & PDPA Regulatory Oversight", "স্বাস্থ্য অধিদপ্তর নিয়ন্ত্রক সংস্থা", "regulator", "GOV-DGHS-00001", "Dhaka", "Dhaka", 23.7776, 90.4054, "regulator", 0),
    ]
    tenants = {}
    for code, name, name_bn, ftype, lic, div, dist, lat, lon, tier, cap in tenants_data:
        t = Tenant(
            code=code, name=name, name_bn=name_bn, facility_type=ftype,
            license_number=lic, division=div, district=dist, lat=lat, lon=lon,
            plan_tier=tier, daily_patient_capacity=cap,
        )
        db.add(t)
        db.flush()
        tenants[code] = t

    # 2. DGDA Drug Catalog
    drugs_seed = [
        ("DGDA-1001", "Paracetamol", "Napa", "Analgesic/Antipyretic", "500mg", "Tablet", 1.2, "Beximco Pharma", ""),
        ("DGDA-1002", "Omeprazole", "Seclo", "PPI", "20mg", "Capsule", 6.0, "Square Pharma", ""),
        ("DGDA-1003", "Amlodipine", "Amdocal", "Calcium Channel Blocker", "5mg", "Tablet", 5.0, "Beximco Pharma", ""),
        ("DGDA-1004", "Metformin", "Comet", "Biguanide", "850mg", "Tablet", 4.5, "Square Pharma", ""),
        ("DGDA-1005", "Azithromycin", "Zimax", "Macrolide Antibiotic", "500mg", "Tablet", 35.0, "Square Pharma", ""),
        ("DGDA-1006", "Amoxicillin", "Moxacil", "Penicillin Antibiotic", "500mg", "Capsule", 8.5, "Square Pharma", "penicillin"),
        ("DGDA-1007", "Ibuprofen", "Profen", "NSAID", "400mg", "Tablet", 3.5, "Incepta Pharma", "nsaid"),
        ("DGDA-1008", "Aspirin", "Ecosprin", "Antiplatelet/NSAID", "75mg", "Tablet", 1.5, "ACME Labs", "aspirin"),
        ("DGDA-1009", "Warfarin", "Warfin", "Anticoagulant", "5mg", "Tablet", 7.0, "Opsonin Pharma", ""),
        ("DGDA-1010", "Sumatriptan", "Sumin", "Triptan", "50mg", "Tablet", 45.0, "Incepta Pharma", ""),
        ("DGDA-1011", "Salbutamol", "Azmasol", "Bronchodilator", "100mcg", "Inhaler", 260.0, "Beximco Pharma", ""),
        ("DGDA-1012", "Clopidogrel", "Clopid", "Antiplatelet", "75mg", "Tablet", 12.0, "Drug International", ""),
        ("DGDA-1013", "Pantoprazole", "Pantonix", "PPI", "40mg", "Tablet", 7.0, "Incepta Pharma", ""),
        ("DGDA-1014", "Insulin Glargine", "Glaritus", "Insulin", "100IU/ml", "Cartridge", 680.0, "Radiant Pharma", ""),
        ("DGDA-1015", "Ciprofloxacin", "Ciprocin", "Fluoroquinolone", "500mg", "Tablet", 15.0, "Square Pharma", ""),
        ("DGDA-1016", "Oral Rehydration Salt", "ORSaline-N", "Electrolyte", "10.25g", "Sachet", 6.0, "SMC", ""),
    ]
    for code, gen, brand, cls, strength, form, price, mfg, agrp in drugs_seed:
        db.add(DrugCatalog(
            dgda_code=code, generic_name=gen, brand_name=brand, drug_class=cls,
            strength=strength, dosage_form=form, unit_price_bdt=price,
            manufacturer=mfg, allergy_group=agrp,
        ))

    # 3. ICD-10 Diagnosis Catalog
    icd_seed = [
        ("I10", "Essential (primary) hypertension", "Cardiovascular"),
        ("E11.9", "Type 2 diabetes mellitus without complications", "Endocrine"),
        ("A90", "Dengue fever (classical dengue)", "Infectious"),
        ("R50.9", "Fever, unspecified", "Symptoms"),
        ("J06.9", "Acute upper respiratory infection, unspecified", "Respiratory"),
        ("K29.7", "Gastritis, unspecified", "Gastrointestinal"),
        ("G43.9", "Migraine, unspecified", "Neurology"),
        ("J45.9", "Asthma, unspecified", "Respiratory"),
        ("A09", "Infectious gastroenteritis and colitis", "Infectious"),
        ("N39.0", "Urinary tract infection, site not specified", "Genitourinary"),
        ("M54.5", "Low back pain", "Musculoskeletal"),
        ("I25.1", "Atherosclerotic heart disease", "Cardiovascular"),
    ]
    for code, desc, cat in icd_seed:
        db.add(ICD10Catalog(code=code, description=desc, category=cat))

    # 4. Patients (migrated from v1 nids.csv & birth_certificates.csv, encrypted with AES-256-GCM)
    patients_seed = [
        ("BD-UHID-000101", "Mir Oliul Pasha Taj", "1988-06-15", "male", "B+", "Dhaka", "Dhaka", "nid", "1988102938475", "+880-1712-938475", ["Penicillin"], ["Essential Hypertension"]),
        ("BD-UHID-000102", "Farhana Yasmin", "1992-12-05", "female", "O+", "Rajshahi", "Rajshahi", "nid", "1992837461524", "+880-1911-837461", [], ["Migraine"]),
        ("BD-UHID-000103", "Naimur Rahman", "1997-03-30", "male", "A+", "Chattogram", "Chattogram", "nid", "1997482910293", "+880-1818-482910", ["NSAID"], ["Asthma"]),
        ("BD-UHID-000104", "Sadia Islam", "2001-08-14", "female", "AB+", "Sylhet", "Sylhet", "nid", "2001582930192", "+880-1919-582930", [], []),
        ("BD-UHID-000105", "Tasnim Ara (Minor)", "2012-07-22", "female", "O+", "Dhaka", "Dhaka", "bc", "2012582910294", "+880-1712-000105", [], []),
        ("BD-UHID-000106", "Michael Chen", "1985-04-10", "male", "A-", "Dhaka", "Dhaka", "passport", "EB-007", "+880-1813-472839", [], ["Type 2 Diabetes"]),
    ]
    patients = {}
    for uhid, name, dob, gender, bg, div, dist, idt, idnum, phone, allergies, chronic in patients_seed:
        p = Patient(
            uhid=uhid, full_name=name, date_of_birth=dob, gender=gender, blood_group=bg,
            division=div, district=dist, identity_type=idt,
            identity_number_enc=encrypt_field(idnum) or "",
            identity_bidx=blind_index(idnum) or uhid,
            phone_enc=encrypt_field(phone) or "",
            address_enc=encrypt_field(f"{dist}, {div}, Bangladesh") or "",
            allergies_json=json.dumps(allergies),
            chronic_conditions_json=json.dumps(chronic),
            home_tenant_id=tenants["DMCH-01"].id,
        )
        db.add(p)
        db.flush()
        patients[uhid] = p

    # 5. Doctors (from v1 doctors_list.csv)
    doctors_seed = [
        ("Dr. Sarah Jenkins", "BMDC-10293", "Internal Medicine", "MMCH-01", "Senior Consultant", 1000),
        ("Dr. Asif Rahman", "BMDC-20482", "Neurology", "RMCH-01", "Associate Professor", 1200),
        ("Dr. Khaleda Akter", "BMDC-30193", "Cardiology", "DMCH-01", "Chief Cardiologist", 1500),
        ("Dr. Tanvir Hossain", "BMDC-60284", "Emergency Medicine", "PRAV-DHK", "Attending Physician", 900),
        ("Dr. Nasreen Begum", "BMDC-70193", "Gynecology", "SOMCH-01", "Consultant", 1000),
    ]
    doctors = {}
    for name, bmdc, spec, tcode, desig, fee in doctors_seed:
        d = Doctor(
            tenant_id=tenants[tcode].id, full_name=name, bmdc_license=bmdc,
            specialty=spec, designation=desig, consultation_fee_bdt=fee,
        )
        db.add(d)
        db.flush()
        doctors[bmdc] = d

    # 6. Pharmacies & Inventory
    ph_main = Pharmacy(
        tenant_id=tenants["LAZZ-DHK"].id,
        name="Lazz Pharma Dhaka (Banani)",
        dgda_license="DGDA-NBR-20039485",
        location="Road 11, Banani, Dhaka",
    )
    db.add(ph_main)
    db.flush()
    inv_seed = [
        ("Paracetamol", "500mg", 2400, 300, 1.2),
        ("Omeprazole", "20mg", 980, 150, 6.0),
        ("Amlodipine", "5mg", 700, 100, 5.0),
        ("Metformin", "850mg", 820, 120, 4.5),
        ("Azithromycin", "500mg", 320, 80, 35.0),
        ("Pantoprazole", "40mg", 45, 100, 7.0),  # Low stock alert
        ("Salbutamol", "100mcg", 150, 30, 260.0),
        ("Sumatriptan", "50mg", 200, 40, 45.0),
        ("Oral Rehydration Salt", "10.25g", 400, 100, 6.0),
    ]
    for gname, stren, qty, reorder, price in inv_seed:
        db.add(PharmacyInventory(
            pharmacy_id=ph_main.id, generic_name=gname, strength=stren,
            stock_qty=qty, reorder_level=reorder, unit_price_bdt=price,
        ))

    # 7. Sandbox RBAC Users (bcrypt hashed passwords)
    pw_hash = hash_password(SANDBOX_PASSWORD)
    users_seed = [
        ("patient@chcs.bd", "Mir Oliul Pasha Taj", "patient", None, patients["BD-UHID-000101"].id, False),
        ("doctor@chcs.bd", "Dr. Sarah Jenkins", "doctor", tenants["MMCH-01"].id, doctors["BMDC-10293"].id, False),
        ("hospital@chcs.bd", "Dhaka Medical Admin", "hospital_admin", tenants["DMCH-01"].id, None, False),
        ("pharmacy@chcs.bd", "Lazz Pharma Dhaka", "pharmacy", tenants["LAZZ-DHK"].id, ph_main.id, False),
        ("regulator@chcs.bd", "DGHS Regulatory Officer", "regulator", tenants["DGHS-REG"].id, None, False),
    ]
    user_map = {}
    for email, name, role, tid, pid, mfa in users_seed:
        u = User(email=email, password_hash=pw_hash, full_name=name, role=role, tenant_id=tid, profile_id=pid, mfa_enabled=mfa)
        db.add(u)
        db.flush()
        user_map[role] = u

    # 8. Sample Clinical Encounter + QR-Signed Prescription + Lab Order
    p0 = patients["BD-UHID-000101"]
    d0 = doctors["BMDC-10293"]
    enc = Encounter(
        tenant_id=tenants["DMCH-01"].id,
        patient_id=p0.id,
        doctor_id=d0.id,
        chief_complaint="Elevated blood pressure with mild morning headache",
        soap_subjective_enc=encrypt_field("Patient reports 3 days of occipital headache, good medication adherence otherwise.") or "",
        soap_objective_enc=encrypt_field("BP 148/92 mmHg, HR 78 bpm, chest clear bilaterally, no pedal edema.") or "",
        soap_assessment_enc=encrypt_field("Essential hypertension, sub-optimally controlled (ICD-10: I10).") or "",
        soap_plan_enc=encrypt_field("Continue Amlodipine 5mg OD, low-sodium diet, home BP diary, review in 2 weeks.") or "",
        icd10_code="I10",
        diagnosis_summary="Essential (primary) hypertension",
        vitals_json=json.dumps({"bp": "148/92", "heart_rate": 78, "temp_c": 36.8, "spo2": 98}),
    )
    db.add(enc)
    db.flush()

    valid_until = datetime.now(timezone.utc) + timedelta(days=30)
    rx_no = "RX-20261224-DEMO01"
    qr = sign_qr_payload({"kind": "rx", "rx_number": rx_no, "patient_id": p0.id, "doctor_bmdc": d0.bmdc_license, "exp": int(valid_until.timestamp())})
    rx = Prescription(
        rx_number=rx_no,
        tenant_id=tenants["DMCH-01"].id,
        encounter_id=enc.id,
        patient_id=p0.id,
        doctor_id=d0.id,
        qr_signature=qr,
        safety_warnings_json="[]",
        status="active",
        valid_until=valid_until,
    )
    db.add(rx)
    db.flush()
    db.add(PrescriptionItem(
        prescription_id=rx.id, dgda_code="DGDA-1003", generic_name="Amlodipine",
        brand_name="Amdocal", strength="5mg", dosage_instruction="0+0+1 after dinner",
        duration_days=30, quantity_prescribed=30, quantity_dispensed=0, unit_price_bdt=5.0,
    ))
    db.add(PrescriptionItem(
        prescription_id=rx.id, dgda_code="DGDA-1002", generic_name="Omeprazole",
        brand_name="Seclo", strength="20mg", dosage_instruction="1+0+1 before meal",
        duration_days=14, quantity_prescribed=28, quantity_dispensed=0, unit_price_bdt=6.0,
    ))
    db.add(LabOrder(
        tenant_id=tenants["DMCH-01"].id, encounter_id=enc.id, patient_id=p0.id,
        test_name="Lipid Profile (Fasting)", loinc_code="57698-3",
        status="completed", result_value="LDL 118", result_unit="mg/dL", reference_range="< 130 mg/dL",
    ))

    # 9. Active Patient Consent Token
    c_exp = datetime.now(timezone.utc) + timedelta(hours=48)
    with AuditSessionLocal() as adb:
        adb.add(ConsentToken(
            patient_id=p0.id,
            granted_to_role="doctor",
            granted_to_user_id=user_map["doctor"].id,
            granted_to_tenant_id=tenants["MMCH-01"].id,
            scope="clinical_read_write",
            record_types_json=json.dumps(["demographics", "allergies", "encounters", "prescriptions", "lab_results"]),
            revoked_record_types_json="[]",
            purpose="Sandbox OPD follow-up consultation",
            otp_hash=hash_otp("482915", p0.id),
            qr_token=sign_qr_payload({"type": "CONSENT", "patient_id": p0.id, "uhid": p0.uhid, "role": "doctor", "exp": int(c_exp.timestamp())}),
            sms_fallback_enabled=True,
            status="active",
            expires_at=c_exp,
        ))
        adb.commit()

    # 9b. Live Ambulance Fleet (12 units across all 8 Bangladesh divisions)
    amb_seed = [
        ("AMB-DHK-01", "DHAKA-METRO-CHA-11-4021", "ICU", "available", "Dhaka", "Shahbagh", 23.7389, 90.3948, "Md. Kamrul Hasan", "+8801711000101", "DMCH-01"),
        ("AMB-DHK-02", "DHAKA-METRO-CHA-11-4022", "ALS", "available", "Dhaka", "Gulshan", 23.7925, 90.4078, "Md. Rafiqul Islam", "+8801711000102", "DMCH-01"),
        ("AMB-DHK-03", "DHAKA-METRO-CHA-11-4023", "ALS", "en_route", "Dhaka", "Dhanmondi", 23.7461, 90.3742, "Md. Sohel Mia", "+8801711000103", "DMCH-01"),
        ("AMB-DHK-04", "DHAKA-METRO-CHA-11-4024", "BLS", "available", "Dhaka", "Uttara", 23.8759, 90.3795, "Md. Tariqul Alam", "+8801711000104", "DMCH-01"),
        ("AMB-CTG-01", "CHATTO-METRO-CHA-12-2011", "ICU", "available", "Chattogram", "Panchlaish", 22.3621, 91.8325, "Md. Nasir Uddin", "+8801711000201", "CMCH-01"),
        ("AMB-CTG-02", "CHATTO-METRO-CHA-12-2012", "ALS", "busy", "Chattogram", "Kotwali", 22.3384, 91.8317, "Md. Faruk Ahmed", "+8801711000202", "CMCH-01"),
        ("AMB-SYL-01", "SYLHET-CHA-11-3011", "ALS", "available", "Sylhet", "Sylhet Sadar", 24.8949, 91.8687, "Md. Jahirul Haque", "+8801711000301", "SOMCH-01"),
        ("AMB-RAJ-01", "RAJSHAHI-CHA-11-5011", "ICU", "available", "Rajshahi", "Boalia", 24.3745, 88.6042, "Md. Mizanur Rahman", "+8801711000401", "RMCH-01"),
        ("AMB-MYM-01", "MYM-CHA-11-6011", "ALS", "available", "Mymensingh", "Mymensingh Sadar", 24.7471, 90.4203, "Md. Rubel Hossain", "+8801711000501", "MMCH-01"),
        ("AMB-KHL-01", "KHULNA-CHA-11-7011", "BLS", "available", "Khulna", "Khulna Sadar", 22.8456, 89.5403, "Md. Ashraful Islam", "+8801711000601", "DMCH-01"),
        ("AMB-BAR-01", "BARISHAL-CHA-11-8011", "BLS", "available", "Barisal", "Barisal Sadar", 22.7010, 90.3535, "Md. Liton Sikder", "+8801711000701", "DMCH-01"),
        ("AMB-RNG-01", "RANGPUR-CHA-11-9011", "ALS", "available", "Rangpur", "Rangpur Sadar", 25.7439, 89.2752, "Md. Habibullah", "+8801711000801", "RMCH-01"),
    ]
    amb_objs = {}
    for cs, plate, vtype, st, dist, upz, lat, lon, drv, phone, tcode in amb_seed:
        a = Ambulance(
            call_sign=cs, plate_number=plate, vehicle_type=vtype, status=st,
            district=dist, upazila=upz, lat=lat, lon=lon, driver_name=drv,
            driver_phone_enc=encrypt_field(phone),
            assigned_hospital_id=tenants[tcode].id if tcode in tenants else None,
            speed_kmh=42.0 if st == "en_route" else 0.0,
        )
        db.add(a)
        db.flush()
        amb_objs[cs] = a

    sos0 = EmergencySOS(
        patient_id=p0.id,
        requester_phone_enc=encrypt_field("+8801711223344"),
        emergency_type="cardiac_emergency",
        severity="critical",
        status="dispatched",
        lat=23.7515,
        lon=90.3885,
        district="Dhaka",
        upazila="Kalabagan",
        dispatched_ambulance_id=amb_objs["AMB-DHK-03"].id,
        destination_hospital_id=tenants["DMCH-01"].id,
        distance_km=2.1,
        eta_minutes=4.5,
        routing_method="haversine_road_factor",
    )
    db.add(sos0)
    db.flush()
    amb_objs["AMB-DHK-03"].current_sos_id = sos0.id

    # 10. Pending HITL OCR Document
    db.add(OCRDocument(
        patient_id=p0.id,
        uploaded_by_user_id=user_map["patient"].id,
        filename="legacy_dmch_prescription_scan.jpg",
        document_type="prescription",
        status="pending_review",
        confidence_score=0.89,
        extracted_json=json.dumps({
            "engine": "chcs-ocr-pipeline-v2-hitl",
            "language_detected": "en+bn",
            "confidence": 0.89,
            "extracted_fields": {
                "chief_complaint": "Fever & mild cough (scanned handwritten slip)",
                "medications": [
                    {"generic_name": "Paracetamol", "strength": "500mg", "dosage": "1+1+1", "days": 5},
                ],
            },
        }),
    ))

    # 11. Verifiable Hospital Audits
    audits_seed = [
        ("DMCH-01", 32.0, 86.0, 92.0, 94.0, True, "Strong PDPA adoption; working to reduce OPD wait times."),
        ("PRAV-DHK", 14.0, 96.0, 98.0, 97.0, True, "Benchmark private network compliance & digital Rx quality."),
        ("MMCH-01", 41.0, 81.0, 85.0, 88.0, True, "Good EHR completeness across outpatient chambers."),
        ("RMCH-01", 38.0, 79.0, 83.0, 76.0, True, "Expanding consent QR rollout at triage desks."),
        ("CMCH-01", 48.0, 74.0, 79.0, 70.0, True, "Action plan for infection control audit improvements."),
        ("SOMCH-01", 29.0, 82.0, 87.0, 85.0, True, "Consistent BMDC license verification across departments."),
    ]
    for tcode, wait, inf, rx_c, pdpa, lic, notes in audits_seed:
        score, grade = compute_hospital_grade(
            avg_wait_minutes=wait, infection_control_score=inf,
            prescription_completeness_pct=rx_c, pdpa_consent_coverage_pct=pdpa, license_valid=lic,
        )
        db.add(HospitalAudit(
            tenant_id=tenants[tcode].id, auditor_user_id=user_map["regulator"].id,
            avg_wait_minutes=wait, infection_control_score=inf,
            prescription_completeness_pct=rx_c, pdpa_consent_coverage_pct=pdpa,
            license_valid=lic, composite_score=score, grade=grade, notes=notes,
        ))

    # 12. Bangladesh Epidemiological Surveillance Outbreak Clusters
    outbreaks_seed = [
        ("Dhaka", "Dhaka", "Dengue Fever", "A90", 412, "critical", 23.8103, 90.4125),
        ("Chattogram", "Chattogram", "Dengue Fever", "A90", 218, "high", 22.3569, 91.7832),
        ("Khulna", "Khulna", "Acute Diarrhea", "A09", 164, "moderate", 22.8456, 89.5403),
        ("Sylhet", "Sylhet", "Viral Fever (URTI)", "J06.9", 132, "moderate", 24.8949, 91.8687),
        ("Rajshahi", "Rajshahi", "Dengue Fever", "A90", 95, "moderate", 24.3636, 88.6241),
        ("Barishal", "Barishal", "Acute Diarrhea", "A09", 187, "high", 22.7010, 90.3535),
        ("Mymensingh", "Mymensingh", "Viral Fever (URTI)", "J06.9", 74, "low", 24.7471, 90.4203),
        ("Rangpur", "Rangpur", "Acute Diarrhea", "A09", 62, "low", 25.7439, 89.2752),
    ]
    for dist, div, disease, icd, cases, sev, lat, lon in outbreaks_seed:
        db.add(EpidemicOutbreak(
            district=dist, division=div, disease=disease, icd10_code=icd,
            case_count=cases, severity=sev, lat=lat, lon=lon,
        ))

    # 13. Genesis Immutable Audit Event
    record_audit_event(
        db,
        action="SYSTEM_INITIALIZED",
        resource_type="platform",
        resource_id="chcs-v2",
        actor_role="system",
        metadata={"version": "2.0.0", "encryption": "AES-256-GCM", "interop": "HL7 FHIR R4"},
    )
    db.commit()
    return True
