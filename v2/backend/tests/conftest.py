"""Test isolation for the CHCS v2 backend.

Every test gets its own freshly created pair of PostgreSQL databases (clinical + PostGIS,
and the separate audit/consent store), so tests never share state and never touch the
development or benchmark databases.

Environment variables:
- CHCS_TEST_BACKEND=postgres (default) or sqlite.
- CHCS_TEST_PG_URL: SQLAlchemy URL of a PostgreSQL server where the test role may CREATE DATABASE,
  e.g. ``postgresql+psycopg2://postgres:secret@localhost:5432/postgres``.
  Default: local peer authentication over the Unix socket as the current OS user.
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

TEST_BACKEND = os.environ.get("CHCS_TEST_BACKEND", "postgres").lower()
PG_ADMIN_URL = os.environ.get(
    "CHCS_TEST_PG_URL", "postgresql+psycopg2://@/postgres?host=/var/run/postgresql"
)

# Must be set before ``app`` is imported anywhere: settings and engines are built at import time.
os.environ["CHCS_ENV"] = "test"
os.environ["REDIS_URL"] = os.environ.get("CHCS_TEST_REDIS_URL", "")  # in-memory cache/lockout unless overridden
os.environ.setdefault("CHCS_ENABLE_SANDBOX_DEMO", "true")
if TEST_BACKEND == "sqlite":
    os.environ["DATABASE_URL"] = "sqlite://"
    os.environ["AUDIT_DATABASE_URL"] = "sqlite://"
else:
    # Placeholder; replaced by the per-test databases before the app starts.
    os.environ["DATABASE_URL"] = PG_ADMIN_URL
    os.environ["AUDIT_DATABASE_URL"] = PG_ADMIN_URL


def _pg_url(db_name: str) -> str:
    base, _, query = PG_ADMIN_URL.partition("?")
    prefix = base.rsplit("/", 1)[0]
    return f"{prefix}/{db_name}" + (f"?{query}" if query else "")


def _admin_engine():
    from sqlalchemy import create_engine

    return create_engine(PG_ADMIN_URL, isolation_level="AUTOCOMMIT", future=True)


def _rebind_engines(clinical_url: str, audit_url: str) -> None:
    """Point every module that holds an engine or sessionmaker at the fresh test databases."""
    from sqlalchemy import create_engine
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.core import database as dbm

    old = [dbm.engine, dbm.audit_engine, dbm.async_engine]
    kwargs: dict = {"pool_pre_ping": True, "future": True}
    if clinical_url.startswith("sqlite"):
        kwargs.update(connect_args={"check_same_thread": False, "timeout": 30}, poolclass=StaticPool)
    engine = create_engine(clinical_url, **kwargs)
    audit_engine = engine if audit_url == clinical_url else create_engine(audit_url, **kwargs)
    session_kw = dict(autoflush=False, autocommit=False, expire_on_commit=False)
    session_local = sessionmaker(bind=engine, **session_kw)
    audit_session_local = sessionmaker(bind=audit_engine, **session_kw)

    async_engine = None
    async_session_local = None
    if clinical_url.startswith("postgresql"):
        async_url = clinical_url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
        async_engine = create_async_engine(async_url, pool_pre_ping=True)
        async_session_local = async_sessionmaker(bind=async_engine, class_=dbm.AsyncSession, **session_kw)

    replacements = {
        "engine": engine,
        "audit_engine": audit_engine,
        "SessionLocal": session_local,
        "AuditSessionLocal": audit_session_local,
        "async_engine": async_engine,
        "AsyncSessionLocal": async_session_local,
    }
    previous = {name: getattr(dbm, name) for name in replacements}
    for module in list(sys.modules.values()):
        if module is None or not getattr(module, "__name__", "").startswith(("app", "tests")):
            continue
        for name, old_obj in previous.items():
            if old_obj is not None and getattr(module, name, None) is old_obj:
                setattr(module, name, replacements[name])
    for name, obj in replacements.items():
        setattr(dbm, name, obj)

    settings = dbm.settings
    settings.DATABASE_URL = clinical_url
    settings.AUDIT_DATABASE_URL = audit_url
    settings.ASYNC_DATABASE_URL = clinical_url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    settings.READ_REPLICA_URL = settings.ASYNC_DATABASE_URL

    for eng in old:
        if eng is not None:
            try:
                eng.dispose()
            except Exception:
                pass


async def _dispose_async(async_engine) -> None:
    await async_engine.dispose()


@pytest.fixture
def fresh_databases(tmp_path):
    """Create isolated databases for one test and drop them afterwards."""
    if TEST_BACKEND == "sqlite":
        clinical = f"sqlite:///{tmp_path / 'clinical.db'}"
        audit = f"sqlite:///{tmp_path / 'audit.db'}"
        _rebind_engines(clinical, audit)
        yield {"clinical": clinical, "audit": audit}
        return

    from sqlalchemy import text

    suffix = uuid.uuid4().hex[:10]
    clinical_name = f"chcs_test_{suffix}"
    audit_name = f"chcs_test_{suffix}_audit"
    admin = _admin_engine()
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{clinical_name}"'))
        conn.execute(text(f'CREATE DATABASE "{audit_name}"'))
    clinical, audit = _pg_url(clinical_name), _pg_url(audit_name)
    try:
        _rebind_engines(clinical, audit)
        yield {"clinical": clinical, "audit": audit}
    finally:
        from app.core import database as dbm

        for eng in (dbm.engine, dbm.audit_engine):
            eng.dispose()
        if dbm.async_engine is not None:
            import asyncio

            asyncio.run(_dispose_async(dbm.async_engine))
        with admin.connect() as conn:
            for name in (clinical_name, audit_name):
                conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def client(fresh_databases):
    from fastapi.testclient import TestClient

    from app.core.rate_limit import rate_store
    from app.main import app

    if hasattr(rate_store, "reset"):
        rate_store.reset()
    with TestClient(app) as c:
        yield c


def pytest_report_header(config):
    return f"CHCS test backend: {TEST_BACKEND}"
