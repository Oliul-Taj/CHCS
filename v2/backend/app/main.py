from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.rate_limit import rate_store
from app.routers import (
    analytics,
    audit,
    auth,
    clinical,
    consents,
    fhir,
    identity,
    ocr,
    patients,
    pharmacy,
)
from app.seeds.seed_data import seed_database

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Production uses Alembic migrations (alembic upgrade head) and never auto-seeds demo users.
    if settings.is_local_dev_or_test:
        Base.metadata.create_all(bind=engine)
        if settings.ENABLE_SANDBOX_DEMO:
            with SessionLocal() as db:
                seed_database(db)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Multi-tenant EHR, e-Prescription, Zero-Knowledge Pharmacy POS, "
        "PDPA 2026 Consent/Audit Ledger, and HL7 FHIR R4 API."
    ),
    openapi_url=f"{settings.API_PREFIX}/openapi.json" if settings.ENABLE_API_DOCS else None,
    docs_url=f"{settings.API_PREFIX}/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url=f"{settings.API_PREFIX}/redoc" if settings.ENABLE_API_DOCS else None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_and_rate_limit_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    client_ip = request.client.host if request.client else "unknown"

    if settings.ENVIRONMENT != "test" and not request.url.path.startswith("/health"):
        if not rate_store.allow_request(client_ip, limit=settings.RATE_LIMIT_PER_MINUTE, window_seconds=60):
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry shortly."},
            )

    response: Response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=()"
    response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    return response


@app.get("/healthz", tags=["System"])
def healthz():
    return {"status": "ok", "version": settings.APP_VERSION, "env": settings.ENVIRONMENT}


@app.get("/readyz", tags=["System"])
def readyz():
    from sqlalchemy import text

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"ready": True, "database": "connected", "encryption": "AES-256-GCM"}
    except Exception:
        return JSONResponse(status_code=503, content={"ready": False, "database": "unavailable"})


prefix = settings.API_PREFIX
app.include_router(auth.router, prefix=prefix)
app.include_router(identity.router, prefix=prefix)
app.include_router(consents.router, prefix=prefix)
app.include_router(patients.router, prefix=prefix)
app.include_router(clinical.router, prefix=prefix)
app.include_router(pharmacy.router, prefix=prefix)
app.include_router(ocr.router, prefix=prefix)
app.include_router(analytics.router, prefix=prefix)
app.include_router(fhir.router, prefix=prefix)
app.include_router(audit.router, prefix=prefix)
