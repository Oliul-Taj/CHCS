# CHCS: Centralized Healthcare System for Bangladesh (NCHDS)

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-REST%20API-000000?logo=flask)
![SQLite](https://img.shields.io/badge/SQLite-dev%20DB-003B57?logo=sqlite)
![Leaflet](https://img.shields.io/badge/Leaflet-GIS-199900?logo=leaflet&logoColor=white)
![Vercel](https://img.shields.io/badge/Deploy-Vercel-black?logo=vercel)
![Status](https://img.shields.io/badge/status-prototype-orange)

**One patient, one lifelong health record.**
CHCS (shown in the app as **NCHDS: National Centralized Healthcare Database System**) is a working prototype of a nationwide digital health backbone for Bangladesh: a centralized healthcare system for everyone involved, from the government and Ministry of Health to hospitals, doctors, pharmacies and patients. It links them through a single record tied to each person's national identity.

Built in May–June 2026 as a research prototype; a poster version was prepared for the June 2026 submission.

## Status and comparison

- **Status:** Local prototype (`v1` Flask and `v2` FastAPI/React); not deployed to a public URL.
- **Collaboration:** Collaboration is invited — open an issue or pull request, or reach out via my [GitHub profile](https://github.com/Oliul-Taj).
- **Comparison:** Unlike facility-scoped EMRs such as [OpenMRS](https://openmrs.org/) and [OpenEMR](https://www.open-emr.org/) or aggregate reporting tools like [DHIS2](https://dhis2.org/), CHCS combines NID-linked patient records, consent-gated OTP access, HMAC-signed pharmacy QR dispensing, AES-256-GCM PII encryption, and district-level epidemic mapping in one codebase.
- **Measured benchmark:** Running `v2/backend/app/services/clinical_safety.py` (`check_prescription_safety`, 5-drug prescription with 2 allergies, 3 conflicts flagged per Rx) via [`benchmarks/bench_clinical_safety.py`](benchmarks/bench_clinical_safety.py) processes 5,000 prescriptions in 90.54 ms (55.2k Rx/s, 18.1 µs/Rx) with zero external API calls.

![CHCS v2 clinical safety benchmark](assets/benchmark-clinical-safety.png)

- **Side-by-side with DDInter:** [`benchmarks/compare_ddinter.py`](benchmarks/compare_ddinter.py) checks the same 40 labelled drug pairs (25 with a known interaction) with the CHCS v2 interaction check and a lookup in the open [DDInter](https://ddinter.scbdd.com/) database. DDInter was right for 82.5% of pairs and CHCS for 60.0%, so DDInter was 37.5% more accurate. CHCS found 9 of the 25 known interactions and DDInter 18; neither raised a false alarm. CHCS uses a short curated list of 12 interactions, and it also checks drug-allergy conflicts, which this lookup does not.

![CHCS v2 vs DDInter interaction check](assets/compare-ddinter.png)

![Terminal output of the CHCS vs DDInter comparison](assets/compare-ddinter-terminal.png)

## v2 Platform (`v2/`)

A modular v2 rewrite lives in [`v2/`](v2/) alongside the original Flask prototype at the repository root.

- **Backend:** FastAPI, SQLAlchemy + Alembic migrations, PostgreSQL (with RLS) or SQLite, Redis-backed rate limiting and login lockout (with in-memory fallback)
- **Frontend:** React 18, TypeScript, Vite (English and Bangla)
- **Security & clinical workflow:** 5-role auth with rotating refresh tokens, TOTP MFA, AES-256-GCM field encryption for patient PII and SOAP notes, enforced patient consent with OTP redemption, HMAC-signed pharmacy QR tokens, SHA-256 audit hash chain, ICD-10 and allergy/drug checks, and HL7 FHIR R4 read endpoints
- **Run & docs:** See [`v2/README.md`](v2/README.md) and [`v2/DEVELOPMENT_PLAN.md`](v2/DEVELOPMENT_PLAN.md), or start with `cd v2 && docker compose up --build`

## Website screenshots
<p align="center">
  <img src="assets/screenshots/01-landing.png" width="860" alt="CHCS landing page with the five portals">
</p>

| Patient Portal | Doctor Portal |
|---|---|
| <img src="assets/screenshots/02-patient-portal.png" width="440"> | <img src="assets/screenshots/04-doctor-portal.png" width="440"> |
| **Hospital Panel** | **Dispensary POS (RBAC)** |
| <img src="assets/screenshots/03-hospital-panel.png" width="440"> | <img src="assets/screenshots/05-pharmacy-pos.png" width="440"> |
| **Ministry Dashboard** | **Ministry Dashboard: night mode** |
| <img src="assets/screenshots/06-ministry-dashboard.png" width="440"> | <img src="assets/screenshots/07-ministry-dashboard-dark.png" width="440"> |

> Screenshots were taken from a local run of this repository with the built-in demo data. Every person, NID and record in the demo is fictional.

More design images and earlier UI captures are in [`assets/designs/`](assets/designs/):

| Citizen portal login | Citizen portal | Patient app concept |
|---|---|---|
| <img src="assets/designs/citizen-day.png" width="280"> | <img src="assets/designs/citizen-night.png" width="280"> | <img src="assets/designs/patient-app-light.png" width="200"> |

| Hospital admin | Doctor dashboard | Ministry dashboard |
|---|---|---|
| <img src="assets/designs/hospital-admin-night.png" width="280"> | <img src="assets/designs/doctor-dashboard-dark.png" width="280"> | <img src="assets/designs/ministry-night.png" width="280"> |

| Pharmacy terminal | Database structure |
|---|---|
| <img src="assets/designs/pharmacy-night.png" width="280"> | <img src="assets/designs/database-structure.png" width="280"> |

## System architecture
<p align="center">
  <img src="assets/system-architecture.png" width="900" alt="CHCS system architecture: five portals, the Flask application, the SQLite database and the epidemic map data">
</p>

The five portals run in the browser and call the Flask application, which resolves each person's identity, applies role-based access and reads and writes the SQLite database. Each patient record is linked to a National Health ID (NHID). The Ministry Portal draws outbreak reports on a Leaflet map of Bangladesh districts. Source: [assets/system-architecture.svg](assets/system-architecture.svg). More design notes are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Features
CHCS is a centralized healthcare system for everyone in the chain, from the government and ministry down to hospitals and patients. Each group gets its own portal on the same national health record:

- **Government / Central Ministry:** national statistics, epidemic density map across 64 districts, outbreak guidelines, malpractice feed, and hospital grading by auditors.
- **Hospitals:** patient verification and enrolment by NID, birth certificate or passport, outpatient ticketing with doctor assignment, and diagnostic billing based on equipment quality.
- **Doctors:** verified login, full patient history on one timeline, ICD-10 diagnosis with generic prescribing, and one-click outbreak reporting to the Ministry.
- **Pharmacies (dispensary POS):** load active prescriptions by scanning the health ID, see only medicine, dosage and quantity, and deduct stock when dispensing.
- **Patients:** personal profile and treatment history, AI personal-nurse panel with medication alarms, OCR import of old paper reports, and malpractice reporting.
- **Shared record:** one National Health ID (NHID) per citizen, role-based access for each portal, smart identity matching, and day and night themes.

---

## Why
Healthcare records in Bangladesh are mostly paper-based and scattered across institutions. Patients repeat expensive tests, doctors cannot see a patient's history, unauthorised medicine sales go unnoticed, and outbreaks are spotted late. CHCS gives every citizen a **National Health ID (NHID)** derived from their NID or birth certificate, and makes that record available, with role-based access, wherever they are treated.

## Portals

| Portal | Route | What it does |
|---|---|---|
| **Central Ministry** | `/ministry` | Live national stats, an epidemic density map across 64 districts, outbreak guidelines, a malpractice feed, and an auditor panel that recalculates hospital grades (A+, A, B, N, Z) |
| **Hospital Panel** | `/hospital` | NID/passport verification and enrolment (including minors via parent NID), outpatient ticketing with doctor assignment, and equipment-quality-based diagnostic billing |
| **Doctor Portal** | `/doctor` | Verified BMDC session, longitudinal patient timeline, ICD-10 diagnosis with generic prescribing, and one-click outbreak reporting to the Ministry |
| **Patient Portal** | `/patient` | Personal profile and treatment history, an AI personal-nurse panel with medication alarms, OCR import of old paper reports, and malpractice reporting |
| **Dispensary POS** | `/pharmacy` | Scan an NHID or NID to load active prescriptions. **RBAC-siloed**: medicine, dosage and quantity only, with no diagnosis or clinical history. Dispensing deducts stock |

### Highlights
- **Smart identity resolution:** Accepts `NID-…`, `BC-…`, passport or bare numbers, case-insensitively, and classifies them automatically.
- **Zero-knowledge pharmacy access:** The pharmacy API never returns clinical data.
- **Epidemic surveillance:** Doctor reports are clustered by district and plotted on a Leaflet map with a Bangladesh GeoJSON overlay.
- **Hospital grading:** An audit matrix covering patient load, satisfaction, cure rate, equipment, doctors, cleanliness, food and architecture produces a dynamic tier.
- **Day and night themes** on every portal.

---

## Poster
<p align="center">
  <img src="assets/poster.jpg" width="620" alt="NCHDS research poster">
</p>

Full-resolution posters are in [`docs/posters/`](docs/posters/). A system architecture overview is in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), with an interactive diagram at [`docs/chcs_architecture_dashboard.html`](docs/chcs_architecture_dashboard.html).

---

## Tech stack
- **Backend:** Python, Flask, Flask-CORS, SQLite (auto-seeded demo database)
- **Frontend:** Server-rendered HTML/CSS/JS portals (Jinja2), Leaflet.js with OpenStreetMap tiles
- **Data:** Bangladesh district GeoJSON and synthetic CSV registries (`data/registries/`)
- **Deploy:** Vercel (`vercel.json`), or any WSGI host (gunicorn)

## Run locally
```bash
git clone https://github.com/Oliul-Taj/CHCS.git
cd CHCS
./setup.sh            # creates a temporary venv, installs deps, starts the server and opens the browser
# or manually:
pip install -r requirements.txt
python app.py         # http://localhost:5000
```

**Demo logins** (seeded, fictional):
- Patient portal or doctor search: `NID-1995827392819`
- Pharmacy scan: `NHID-3849-1029-4820-2`

The SQLite database (`nchds.db`) is created and seeded on first run and is never committed.

## Project structure
```
CHCS/
├── app.py                 # Flask app + REST API (identity resolver, RBAC, grading, outbreaks)
├── templates/             # landing, patient, hospital, doctor, pharmacy, ministry portals
├── data/bangladesh.geojson
├── v2/                    # FastAPI + React/TypeScript v2 platform (backend, frontend, Docker, Alembic)
└── .github/workflows/     # CI workflow for v2 backend and frontend

```

## Project charter
- [Project Shepherd charter (Markdown)](docs/PROJECT_SHEPHERD_CHARTER.md): scope, architecture, deliverables and quality gates for the prototype.

## Roadmap
HL7 FHIR interoperability, NID/BRIS integration, a PostgreSQL cluster with an event pipeline for national-scale concurrency, and a pilot at selected hospitals before district-level rollout.

## Author
**Mir Oliul Pasha Taj**, Department of Electronics & Telecommunication Engineering, Rajshahi University of Engineering & Technology (RUET)
[GitHub](https://github.com/Oliul-Taj) · [LinkedIn](https://www.linkedin.com/in/mir-oliul-pasha-taj)

> This is a research prototype. It is not connected to any real government database and must not be used with real patient data.
