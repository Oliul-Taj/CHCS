from __future__ import annotations

from typing import AsyncGenerator, Generator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Primary Clinical + PostGIS Geo database models."""
    pass


class AuditBase(DeclarativeBase):
    """Isolated Audit & Consent database models (separation of duties)."""
    pass


settings = get_settings()

# 1. Primary Clinical + PostGIS DB (sync + async engines)
_connect_args = {}
_pool_kwargs = {}
if settings.DATABASE_URL.startswith("sqlite"):
    _connect_args = {"check_same_thread": False, "timeout": 30}
    # SQLite allows one writer at a time. When the audit/consent store shares the same SQLite
    # file, a second pooled connection writing audit rows while the request session holds an
    # open write transaction deadlocks ("database is locked"). Share one connection instead.
    if settings.AUDIT_DATABASE_URL == settings.DATABASE_URL:
        _pool_kwargs = {"poolclass": StaticPool}
else:
    _pool_kwargs = {
        "pool_size": settings.DB_POOL_SIZE,
        "max_overflow": settings.DB_MAX_OVERFLOW,
        "pool_recycle": 1800,
    }

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=_connect_args,
    pool_pre_ping=True,
    future=True,
    **_pool_kwargs,
)

if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

# Async engine (used by high-throughput analytics, geo, and ambulance endpoints)
async_engine = None
AsyncSessionLocal = None
if settings.ASYNC_DATABASE_URL.startswith("postgresql+asyncpg://"):
    async_engine = create_async_engine(
        settings.ASYNC_DATABASE_URL,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_pre_ping=True,
        pool_recycle=1800,
    )
    AsyncSessionLocal = async_sessionmaker(
        bind=async_engine, autoflush=False, autocommit=False, expire_on_commit=False, class_=AsyncSession
    )

# 2. Separate Audit & Consent DB
_audit_connect_args = {}
_audit_pool_kwargs = {}
if settings.AUDIT_DATABASE_URL.startswith("sqlite"):
    _audit_connect_args = {"check_same_thread": False, "timeout": 30}
else:
    _audit_pool_kwargs = {"pool_size": 10, "max_overflow": 20, "pool_recycle": 1800}

audit_engine = (
    engine
    if settings.AUDIT_DATABASE_URL == settings.DATABASE_URL
    else create_engine(
        settings.AUDIT_DATABASE_URL,
        connect_args=_audit_connect_args,
        pool_pre_ping=True,
        future=True,
        **_audit_pool_kwargs,
    )
)
AuditSessionLocal = sessionmaker(bind=audit_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


def get_audit_db() -> Generator[Session, None, None]:
    db = AuditSessionLocal()
    try:
        yield db
    finally:
        db.close()


def set_pg_rls_context(db: Session, role: str = "patient", tenant_id: Optional[str] = None, user_id: Optional[str] = None) -> None:
    """Propagate authenticated actor context into PostgreSQL session for RLS policies."""
    if not settings.DATABASE_URL.startswith("postgresql"):
        return
    try:
        db.execute(
            text("SELECT set_config('app.current_role', :r, true), set_config('app.current_tenant_id', :tid, true)"),
            {"r": str(role or ""), "tid": str(tenant_id or "")},
        )
    except Exception:
        pass
