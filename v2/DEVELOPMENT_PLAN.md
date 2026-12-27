# CHCS v2 — Architecture & Engineering Plan

Version: 2.1.0  
Baseline: `../v1/` (single-file Flask prototype, archived)

## 1. Architecture Overview

CHCS v2 is structured as a modular FastAPI backend with a strict-TypeScript React SPA frontend targeting private clinics, hospitals, and pharmacies in Bangladesh, with an HL7 FHIR R4 read facade for DGHS SeHR / OpenMRS+ interoperability.

### Core Security & Privacy Controls
- **Authentication & RBAC:** Short-lived JWT access tokens + rotating refresh tokens (with automatic client refresh on 401), `bcrypt` password hashing, 5-role RBAC (`patient`, `doctor`, `hospital_admin`, `pharmacy`, `regulator`), login failure lockout (Redis-backed when `REDIS_URL` is set, in-memory fallback otherwise), and optional RFC 6238 TOTP MFA (`/api/v1/auth/mfa/setup` and `/confirm`).
- **Patient Consent Enforcement:** Patients create time-bound consent tokens (`status: pending`) with a 6-digit OTP and signed QR token. Clinicians/admins redeem the OTP or QR via `POST /api/v1/consents/redeem` to activate access. Doctors and hospital admins cannot view a patient's timeline, allergies, SOAP notes, or FHIR resources without an active, non-expired, non-revoked consent. Unredeemed OTPs are never returned to non-patient roles.
- **Zero-Knowledge Pharmacy Silo:** Pharmacy lookup (`GET /api/v1/pharmacy/lookup`) and dispense (`POST /api/v1/pharmacy/dispense`) require a valid HMAC-SHA256 signed QR token (`CHCS2.*`). Raw prescription numbers are rejected, `GET /api/v1/pharmacy/prescriptions` is scoped strictly to prescriptions already dispensed by that pharmacy, and diagnoses/ICD-10/SOAP fields are excluded from all pharmacy projections.
- **Encryption & Audit Ledger:** Patient PII (ID number, phone, address) and encounter SOAP notes are encrypted at rest with AES-256-GCM (`v2gcm:` prefix) with HMAC-SHA256 blind indexes for exact lookups. Sensitive reads and writes append to a SHA-256 hash-chained `audit_events` table verifiable via `GET /api/v1/audit/verify`.
- **Database Migrations & PostgreSQL RLS:** Schema is managed by Alembic (`backend/alembic/versions/0001_initial_schema.py`). In Docker/PostgreSQL deployments, `infra/postgres/01_extensions.sql` enables PostGIS/pgcrypto at init time, and `backend/docker-entrypoint.sh` runs `alembic upgrade head` followed by `infra/postgres/schema_rls.sql` so RLS policies and the append-only audit trigger attach after tables exist.

## 2. Repository Structure

```text
v2/
├── .env.example
├── .gitignore
├── DEVELOPMENT_PLAN.md
├── README.md
├── docker-compose.yml
├── start_v2.sh
├── .github/workflows/ci.yml
├── infra/postgres/
│   ├── 01_extensions.sql
│   └── schema_rls.sql
├── backend/
│   ├── Dockerfile
│   ├── .dockerignore
│   ├── docker-entrypoint.sh
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/0001_initial_schema.py
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── core/            # config, database, crypto, security, totp, consent, rate_limit, audit
│   │   ├── models/          # entities.py (19 SQLAlchemy 2.0 ORM models)
│   │   ├── schemas/         # dto.py (Pydantic v2 request schemas)
│   │   ├── services/        # clinical_safety, fhir_mapper, grading, identity, ocr_pipeline
│   │   ├── routers/         # auth, identity, consents, patients, clinical, pharmacy, ocr, analytics, fhir, audit
│   │   └── seeds/           # seed_data.py (dev/test only)
│   └── tests/
│       └── test_chcs_v2.py
└── frontend/
    ├── Dockerfile
    ├── .dockerignore
    ├── nginx.conf
    ├── package.json
    ├── package-lock.json
    ├── tsconfig.json
    ├── vite.config.ts
    ├── index.html
    ├── public/data/bangladesh.geojson
    └── src/
        ├── App.tsx
        ├── main.tsx
        ├── index.css
        ├── types/api.ts
        ├── lib/api.ts
        ├── i18n/translations.ts
        ├── components/
        │   ├── AuthModal.tsx
        │   ├── BangladeshMap.tsx
        │   └── Scene3D.tsx
        └── portals/
            ├── PatientPortal.tsx
            ├── DoctorPortal.tsx
            ├── HospitalPortal.tsx
            ├── PharmacyPortal.tsx
            └── RegulatorPortal.tsx
```

## 3. External Adapter Boundaries

- `backend/app/services/ocr_pipeline.py` defines an `OCRProvider` protocol. `SimulatedOCRProvider` is used only in `development`/`test` and sets `simulated: true` on every response.
- `backend/app/services/identity.py` defines an `IdentityVerificationProvider` protocol. `SimulatedPorichoyProvider` performs format validation only and returns `simulated: true`, `live_verified: false`.

## 4. Verification Gates (CI)

- `ruff check app tests`
- `alembic upgrade head` against a clean database
- `CHCS_ENV=test pytest -v`
- `npx tsc --noEmit` (strict TypeScript, zero `any`)
- `npm run build` (Vite production bundle)
