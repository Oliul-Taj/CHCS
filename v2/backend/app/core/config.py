from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Dict, List

# v2/ directory (backend/app/core/config.py -> parents[3])
V2_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = Path(__file__).resolve().parents[2]


def _load_dotenv_files() -> None:
    """Load v2/.env (or backend/.env) for local development.

    Real environment variables always win over values in the file, so Docker,
    Kubernetes and CI settings are never overridden.
    """
    for candidate in (V2_DIR / ".env", BACKEND_DIR / ".env"):
        if not candidate.is_file():
            continue
        for raw in candidate.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):]
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
        break


_load_dotenv_files()


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env(name: str, default: str = "") -> str:
    """Environment value, treating empty strings as unset."""
    value = os.getenv(name)
    return value if value is not None and value.strip() != "" else default


class Settings:
    """Centralized CHCS v2.1 runtime configuration (see v2/.env.example)."""

    def __init__(self) -> None:
        self.APP_NAME: str = _env("CHCS_APP_NAME", "CHCS National Digital Health Platform")
        self.APP_VERSION: str = "2.1.0"
        self.ENVIRONMENT: str = _env("CHCS_ENV", "development").lower()
        self.API_PREFIX: str = "/api/v1"

        # Primary clinical + PostGIS database. Local default: SQLite file in backend/data/.
        default_db = f"sqlite:///{BACKEND_DIR / 'data' / 'chcs_v2.db'}"
        self.DATABASE_URL: str = _env("DATABASE_URL", default_db)
        # Async primary database URL (derived automatically if not explicitly set)
        default_async = self.DATABASE_URL.replace("postgresql+psycopg2://", "postgresql+asyncpg://")
        if default_async.startswith("postgresql://"):
            default_async = default_async.replace("postgresql://", "postgresql+asyncpg://", 1)
        self.ASYNC_DATABASE_URL: str = _env("ASYNC_DATABASE_URL", default_async)

        # Optional read replica URL (defaults to primary if unset)
        self.READ_REPLICA_URL: str = _env("READ_REPLICA_URL", self.ASYNC_DATABASE_URL)

        # Dedicated audit & consent store (separation of duties); defaults to the primary database
        self.AUDIT_DATABASE_URL: str = _env("AUDIT_DATABASE_URL", self.DATABASE_URL)

        # Redis cache, distributed rate limiter & ambulance pub/sub (in-memory fallback if unavailable)
        self.REDIS_URL: str = _env("REDIS_URL", "redis://127.0.0.1:6379/0")
        self.CACHE_TTL_SECONDS: int = int(_env("CHCS_CACHE_TTL_SECONDS", "30"))

        # Connection pool tuning
        self.DB_POOL_SIZE: int = int(_env("CHCS_DB_POOL_SIZE", "20"))
        self.DB_MAX_OVERFLOW: int = int(_env("CHCS_DB_MAX_OVERFLOW", "30"))

        # Security secrets: development/test use deterministic dev-only values;
        # production/staging must set explicit secrets.
        dev = self.ENVIRONMENT in {"development", "test"}
        self.JWT_SECRET_KEY: str = _env(
            "CHCS_JWT_SECRET",
            "dev-only-chcs-jwt-secret-change-in-production-64bytes-minimum!!" if dev else "",
        )
        self.JWT_ALGORITHM: str = "HS256"
        self.ACCESS_TOKEN_EXPIRE_MINUTES: int = int(
            _env("CHCS_ACCESS_EXPIRE_MIN", _env("CHCS_ACCESS_TOKEN_MINUTES", "30"))
        )
        self.REFRESH_TOKEN_EXPIRE_DAYS: int = int(
            _env("CHCS_REFRESH_EXPIRE_DAYS", _env("CHCS_REFRESH_TOKEN_DAYS", "7"))
        )
        self.ACCESS_TOKEN_MINUTES: int = self.ACCESS_TOKEN_EXPIRE_MINUTES
        self.REFRESH_TOKEN_DAYS: int = self.REFRESH_TOKEN_EXPIRE_DAYS
        self.JWT_SECRET: str = self.JWT_SECRET_KEY

        # Versioned key ring for AES-256-GCM field encryption & key rotation
        self.FIELD_ENCRYPTION_KEY: str = _env(
            "CHCS_FIELD_ENCRYPTION_KEY",
            "dev-only-chcs-aes256-master-key-change-in-production-32bytes!" if dev else "",
        )
        self.ACTIVE_ENCRYPTION_KEY_ID: str = _env("CHCS_ACTIVE_KEY_ID", "k2")
        raw_ring = _env(
            "CHCS_ENCRYPTION_KEY_RING",
            f"k1:{self.FIELD_ENCRYPTION_KEY},k2:{self.FIELD_ENCRYPTION_KEY}-v21-rotated",
        )
        self.ENCRYPTION_KEY_RING: Dict[str, str] = {}
        for part in raw_ring.split(","):
            if ":" in part:
                kid, secret = part.split(":", 1)
                self.ENCRYPTION_KEY_RING[kid.strip()] = secret.strip()
        if self.ACTIVE_ENCRYPTION_KEY_ID not in self.ENCRYPTION_KEY_RING:
            self.ENCRYPTION_KEY_RING[self.ACTIVE_ENCRYPTION_KEY_ID] = self.FIELD_ENCRYPTION_KEY

        self.QR_SIGNING_SECRET: str = _env(
            "CHCS_QR_SIGNING_SECRET",
            "dev-only-chcs-qr-hmac-secret-change-in-production-32bytes!" if dev else "",
        )

        if not dev:
            missing = [
                name
                for name, value in (
                    ("CHCS_JWT_SECRET", self.JWT_SECRET_KEY),
                    ("CHCS_FIELD_ENCRYPTION_KEY", self.FIELD_ENCRYPTION_KEY),
                    ("CHCS_QR_SIGNING_SECRET", self.QR_SIGNING_SECRET),
                )
                if not value
            ]
            if missing:
                raise RuntimeError(f"Missing required secrets for {self.ENVIRONMENT}: {', '.join(missing)}")

        # Optional OSRM road routing server for ambulance ETA
        self.OSRM_BASE_URL: str = os.getenv("CHCS_OSRM_BASE_URL", "")

        # CORS & rate limiting
        raw_origins = _env(
            "CHCS_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080",
        )
        self.CORS_ORIGINS: List[str] = [o.strip() for o in raw_origins.split(",") if o.strip()]
        self.RATE_LIMIT_ENABLED: bool = _parse_bool(os.getenv("CHCS_RATE_LIMIT_ENABLED"), default=True)
        self.RATE_LIMIT_PER_MINUTE: int = int(
            _env("CHCS_RATE_LIMIT_PER_MINUTE", _env("CHCS_RATE_LIMIT_PER_MIN", "600"))
        )
        self.LOGIN_MAX_FAILURES: int = int(_env("CHCS_LOGIN_MAX_FAILURES", "5"))
        self.LOGIN_LOCKOUT_SECONDS: int = int(_env("CHCS_LOGIN_LOCKOUT_SECONDS", "900"))
        self.MAX_USERS: int = 0  # 0 = unlimited (no hard user/patient/record caps)
        self.ENABLE_SANDBOX_DEMO: bool = _parse_bool(os.getenv("CHCS_ENABLE_SANDBOX_DEMO"), default=dev)

        # Interactive API docs at /api/v1/docs: on by default outside production.
        self.ENABLE_API_DOCS: bool = _parse_bool(
            os.getenv("CHCS_ENABLE_API_DOCS"), default=self.ENVIRONMENT != "production"
        )

        # External adapter modes ("simulated" for local evaluation)
        self.OCR_PROVIDER: str = _env("CHCS_OCR_PROVIDER", "simulated").lower()
        self.IDENTITY_PROVIDER: str = _env("CHCS_IDENTITY_PROVIDER", "simulated").lower()

    @property
    def is_local_dev_or_test(self) -> bool:
        return self.ENVIRONMENT in {"development", "test"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
