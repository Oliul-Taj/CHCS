from __future__ import annotations

import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.cache import cache
from app.core.config import get_settings
from app.core.crypto import key_ring_status
from app.core.database import AuditBase, Base, SessionLocal, audit_engine, engine
from app.routers import (
    ambulances,
    analytics,
    audit,
    auth,
    clinical,
    consents,
    emergency_extras,
    fhir,
    identity,
    ocr,
    patients,
    pharmacy,
)
from app.seeds.seed_data import seed_database
from app.services.clinical_safety import get_interaction_engine_stats, load_ddinter_db
from app.services.geo_service import init_postgis_boundaries

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    AuditBase.metadata.create_all(bind=audit_engine)
    load_ddinter_db()  # Warm 130,422 DDInter pairs once at startup (~65ms)
    if settings.is_local_dev_or_test and settings.ENABLE_SANDBOX_DEMO:
        with SessionLocal() as db:
            init_postgis_boundaries(db)
            seed_database(db)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "CHCS v2.1: Multi-database, PostGIS-validated, Redis-cached, load-balanced "
        "National Digital Health Platform with live ambulance tracking, ABDM-style "
        "granular consent, 100% field-level AES-256-GCM encryption with key rotation, "
        "and DDInter + high-alert clinical safety checks."
    ),
    lifespan=lifespan,
    openapi_url=f"{settings.API_PREFIX}/openapi.json" if settings.ENABLE_API_DOCS else None,
    docs_url=f"{settings.API_PREFIX}/docs" if settings.ENABLE_API_DOCS else None,
    redoc_url=f"{settings.API_PREFIX}/redoc" if settings.ENABLE_API_DOCS else None,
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

    t0 = time.perf_counter()
    if settings.RATE_LIMIT_ENABLED and settings.ENVIRONMENT != "test" and not request.url.path.startswith(("/health", "/readyz", "/metrics")):
        if not cache.allow_request(client_ip, limit=settings.RATE_LIMIT_PER_MINUTE, window_seconds=60):
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Please retry shortly."})

    response: Response = await call_next(request)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    _METRICS["requests_total"] += 1
    _METRICS["latency_ms_sum"] += dt_ms
    if response.status_code < 400:
        _METRICS["requests_2xx"] += 1
    elif response.status_code < 500:
        _METRICS["requests_4xx"] += 1
    else:
        _METRICS["requests_5xx"] += 1
    # CDN-cacheable public read endpoints
    if request.method == "GET" and request.url.path in (
        "/api/v1/clinical/drugs",
        "/api/v1/analytics/overview",
        "/api/v1/analytics/outbreaks/clusters",
    ):
        response.headers["Cache-Control"] = "public, max-age=30, stale-while-revalidate=60"
    response.headers["X-Request-ID"] = req_id
    response.headers["X-CHCS-Version"] = settings.APP_VERSION
    response.headers["X-Replica-ID"] = os.getenv("CHCS_REPLICA_ID", "api-local")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    return response


@app.get("/healthz", tags=["System"])
def healthz():
    return {
        "status": "ok",
        "version": settings.APP_VERSION,
        "replica": os.getenv("CHCS_REPLICA_ID", "api-local"),
        "env": settings.ENVIRONMENT,
    }


@app.get("/readyz", tags=["System"])
def readyz():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        with audit_engine.connect() as aconn:
            aconn.execute(text("SELECT 1"))
        return {
            "ready": True,
            "clinical_database": "connected",
            "audit_consent_database": "connected" if audit_engine is not engine else "shared",
            "redis_cache": "connected" if cache.redis_connected else "fallback_memory",
            "encryption": key_ring_status(),
            "clinical_safety": get_interaction_engine_stats(),
        }
    except Exception as exc:
        return JSONResponse(status_code=503, content={"ready": False, "error": str(exc)[:180]})



# Lightweight Prometheus text-format metrics (zero extra dependencies, works under high concurrency)
_METRICS = {
    "requests_total": 0,
    "requests_2xx": 0,
    "requests_4xx": 0,
    "requests_5xx": 0,
    "latency_ms_sum": 0.0,
}

@app.get("/metrics", tags=["Observability"])
def prometheus_metrics():
    lines = [
        "# HELP chcs_http_requests_total Total HTTP requests handled by this API replica",
        "# TYPE chcs_http_requests_total counter",
        f'chcs_http_requests_total{{status="all"}} {_METRICS["requests_total"]}',
        f'chcs_http_requests_total{{status="2xx"}} {_METRICS["requests_2xx"]}',
        f'chcs_http_requests_total{{status="4xx"}} {_METRICS["requests_4xx"]}',
        f'chcs_http_requests_total{{status="5xx"}} {_METRICS["requests_5xx"]}',
        "# HELP chcs_http_request_duration_ms_sum Cumulative HTTP request duration in ms",
        "# TYPE chcs_http_request_duration_ms_sum counter",
        f'chcs_http_request_duration_ms_sum {_METRICS["latency_ms_sum"]:.3f}',
        f'chcs_redis_connected {1 if cache.redis_connected else 0}',
    ]
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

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
app.include_router(ambulances.router, prefix=prefix)
app.include_router(emergency_extras.router, prefix=prefix)
