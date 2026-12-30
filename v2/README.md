# CHCS v2

Multi-tenant Electronic Health Record (EHR), e-Prescription, Zero-Knowledge Pharmacy POS, PDPA 2026 Consent/Audit Ledger, and HL7 FHIR R4 API for Bangladesh private clinics, hospitals, and pharmacies.

CHCS v2 is the default application. The earlier Flask prototype is archived as legacy under [`../legacy/v1/`](../legacy/v1/). Architecture details and phased notes are in [DEVELOPMENT_PLAN.md](./DEVELOPMENT_PLAN.md).

## Stack

- **Backend:** FastAPI, SQLAlchemy 2.0, Alembic migrations, Pydantic v2, PyJWT, bcrypt, AES-256-GCM field encryption (`cryptography`), Redis (optional, with in-memory fallback for rate limiting and login lockout).
- **Frontend:** React 18, TypeScript (strict mode), Vite, Tailwind CSS, Three.js, SVG Bangladesh GeoJSON map, English and Bangla localization.
- **Database:** PostgreSQL 16 + PostGIS + Row-Level Security (production); SQLite (local development and tests, configurable journal mode via `CHCS_SQLITE_JOURNAL_MODE`, defaulting to `DELETE` for safety on NTFS/network mounts).

## Local Development

1. Copy `.env.example` to `.env` and adjust values if needed. The backend loads `v2/.env` automatically; real environment variables take precedence.
2. Create a Python 3.12+ virtual environment in `backend/.venv` and install dev dependencies:
   ```bash
   cd backend
   python3 -m venv .venv
   .venv/bin/pip install -r requirements-dev.txt
   ```
3. Install frontend dependencies:
   ```bash
   cd frontend
   npm ci
   ```
4. Run both servers:
   ```bash
   ./start_v2.sh
   ```
   - Frontend: `http://127.0.0.1:5173`
   - API docs (disabled automatically in production): `http://127.0.0.1:8000/api/v1/docs`
   - FHIR R4 metadata: `http://127.0.0.1:8000/api/v1/fhir/r4/metadata`

### Local Sandbox Accounts (`development` / `test` only)

Sandbox accounts are seeded only when `CHCS_ENV` is `development` or `test` and `CHCS_ENABLE_SANDBOX_DEMO=true`. Production never seeds demo accounts.

| Role | Email | Notes |
|---|---|---|
| Patient | `patient@chcs.bd` | Encrypted profile, consent OTP creation/revocation, QR prescriptions |
| Doctor | `doctor@chcs.bd` | Consent OTP redemption, SOAP/ICD-10, DGDA catalog, allergy/DDI checks |
| Hospital Admin | `hospital@chcs.bd` | Facility registry and weighted quality audit grading |
| Pharmacy | `pharmacy@chcs.bd` | Signed-QR zero-knowledge lookup, partial dispense, 5% VAT receipt |
| Regulator | `regulator@chcs.bd` | Outbreak GIS map, SHA-256 audit chain verification, FHIR metadata |

Local sandbox password: `ChcsV2!2026`.

## Migrations & Tests

```bash
cd backend
# Apply Alembic migrations (clinical DB, then the audit & consent DB)
.venv/bin/alembic upgrade head
.venv/bin/alembic -n audit upgrade head

# Check that the migrations match the models
.venv/bin/alembic check
.venv/bin/alembic -n audit check

# Lint and run test suite
.venv/bin/ruff check .
CHCS_ENV=test .venv/bin/pytest -v
```

Frontend type-check and production bundle:

```bash
cd frontend
npx tsc --noEmit
npm run build
npm run lint
```

## Production Stack (Docker Compose)

```bash
export CHCS_JWT_SECRET="$(openssl rand -hex 32)"
export CHCS_FIELD_ENCRYPTION_KEY="$(openssl rand -hex 32)"
export CHCS_QR_SIGNING_SECRET="$(openssl rand -hex 32)"
export POSTGRES_PASSWORD="$(openssl rand -hex 24)"
docker compose up --build
```

On startup, the backend entrypoint runs `alembic upgrade head` and then applies `infra/postgres/schema_rls.sql` (RLS policies on `encounters`/`prescriptions` and append-only trigger on `audit_events`). The frontend container serves the built SPA via Nginx and proxies `/api/`, `/healthz`, and `/readyz` to the backend service.

## Simulated vs. Live External Adapters

- **OCR (`CHCS_OCR_PROVIDER`):** Defaults to `simulated` in dev/test and returns `simulated: true` in responses. A live OCR provider (Vision LLM or Tesseract `ben+eng`) must be wired before production clinical use.
- **Identity / Porichoy (`CHCS_IDENTITY_PROVIDER`):** Defaults to `simulated` (format validation only, returning `simulated: true` and `live_verified: false`). Swap in a live Porichoy REST adapter for government NID verification.
