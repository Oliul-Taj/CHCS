from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

_VALID_SQLITE_JOURNAL_MODES = {"DELETE", "TRUNCATE", "PERSIST", "MEMORY", "WAL", "OFF"}


class Settings:
    """Environment-driven configuration for CHCS v2.

    Deterministic dev secrets and sandbox seeding are only enabled when
    ENVIRONMENT is 'development' or 'test'. Production/staging require explicit
    environment variables.
    """

    def __init__(self) -> None:
        self.APP_NAME: str = "CHCS v2 — Healthcare Network & FHIR EHR API"
        self.APP_VERSION: str = "2.1.0"
        self.ENVIRONMENT: str = os.getenv("CHCS_ENV", "development").strip().lower()
        self.API_PREFIX: str = "/api/v1"
        self.TIMEZONE: str = "Asia/Dhaka"

        default_db = f"sqlite:///{DATA_DIR / 'chcs_v2.db'}"
        self.DATABASE_URL: str = os.getenv("DATABASE_URL", default_db)

        raw_journal = os.getenv("CHCS_SQLITE_JOURNAL_MODE", "DELETE").strip().upper()
        self.SQLITE_JOURNAL_MODE: str = (
            raw_journal if raw_journal in _VALID_SQLITE_JOURNAL_MODES else "DELETE"
        )

        self.REDIS_URL: str = os.getenv("REDIS_URL", "").strip()

        raw_jwt = os.getenv("CHCS_JWT_SECRET")
        if not raw_jwt:
            if self.is_local_dev_or_test:
                raw_jwt = "dev-only-jwt-secret-change-in-production-chcs-v2-2026"
            else:
                raise RuntimeError("CHCS_JWT_SECRET must be set in production")
        self.JWT_SECRET: str = raw_jwt
        self.JWT_ALGORITHM: str = "HS256"
        self.ACCESS_TOKEN_MINUTES: int = int(os.getenv("CHCS_ACCESS_TOKEN_MINUTES", "60"))
        self.REFRESH_TOKEN_DAYS: int = int(os.getenv("CHCS_REFRESH_TOKEN_DAYS", "7"))

        raw_enc = os.getenv("CHCS_FIELD_ENCRYPTION_KEY")
        if not raw_enc:
            if self.is_local_dev_or_test:
                raw_enc = "dev-only-aes-256-gcm-key-change-in-prod-chcs-v2-pdpa"
            else:
                raise RuntimeError("CHCS_FIELD_ENCRYPTION_KEY must be set in production")
        self.FIELD_ENCRYPTION_KEY: str = raw_enc

        raw_qr = os.getenv("CHCS_QR_SIGNING_SECRET")
        if not raw_qr:
            if self.is_local_dev_or_test:
                raw_qr = "dev-only-qr-hmac-secret-chcs-v2-prescription-sign"
            else:
                raise RuntimeError("CHCS_QR_SIGNING_SECRET must be set in production")
        self.QR_SIGNING_SECRET: str = raw_qr

        cors_env = os.getenv(
            "CHCS_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://localhost:8080",
        )
        self.CORS_ORIGINS: List[str] = [o.strip() for o in cors_env.split(",") if o.strip()]

        self.RATE_LIMIT_PER_MINUTE: int = int(os.getenv("CHCS_RATE_LIMIT_PER_MIN", "180"))
        self.LOGIN_MAX_FAILURES: int = int(os.getenv("CHCS_LOGIN_MAX_FAILURES", "5"))
        self.LOGIN_LOCKOUT_SECONDS: int = int(os.getenv("CHCS_LOGIN_LOCKOUT_SECONDS", "900"))

        default_sandbox = "true" if self.is_local_dev_or_test else "false"
        self.ENABLE_SANDBOX_DEMO: bool = (
            os.getenv("CHCS_ENABLE_SANDBOX_DEMO", default_sandbox).lower() == "true"
        )

        default_docs = "false" if self.ENVIRONMENT == "production" else "true"
        self.ENABLE_API_DOCS: bool = (
            os.getenv("CHCS_ENABLE_API_DOCS", default_docs).lower() == "true"
        )

        self.OCR_PROVIDER: str = os.getenv("CHCS_OCR_PROVIDER", "simulated").strip().lower()
        self.IDENTITY_PROVIDER: str = os.getenv("CHCS_IDENTITY_PROVIDER", "simulated").strip().lower()

    @property
    def is_local_dev_or_test(self) -> bool:
        return self.ENVIRONMENT in ("development", "test")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
