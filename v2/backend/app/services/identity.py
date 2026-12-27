from __future__ import annotations

import re
from typing import Any, Dict, Protocol, Tuple

from app.core.config import get_settings


class IdentityVerificationProvider(Protocol):
    name: str
    is_simulated: bool

    def verify(self, clean_id: str, id_type: str) -> Dict[str, Any]:
        ...


def resolve_identity(raw: str) -> Tuple[str, str]:
    """Prefix-independent, case-insensitive Bangladesh identity resolver.

    Supports NID (10-17 digits), Birth Certificate (13-17 digits), Passport (e.g. EB-007),
    and CHCS UHID (BD-UHID-...).
    """
    if not raw:
        return "", "unknown"
    cleaned = raw.strip().upper()
    cleaned = re.sub(r"^(NID|BC|BIRTH|PASSPORT|PP|UHID)[\s:\-#]*", "", cleaned).strip()

    if cleaned.startswith("BD-UHID-"):
        return cleaned, "uhid"
    if re.fullmatch(r"\d{10,17}", cleaned):
        if cleaned.startswith(("201", "202")) and len(cleaned) >= 13:
            return cleaned, "bc"
        return cleaned, "nid"
    if re.fullmatch(r"[A-Z]{1,2}-?\d{3,10}", cleaned):
        return cleaned, "passport"
    return cleaned, "unknown"


class SimulatedPorichoyProvider:
    """Format-only sandbox adapter for Bangladesh Election Commission Porichoy.

    Explicitly marks responses as simulated (live_verified=False) so format checks
    are never presented as live government identity verification.
    """

    name = "porichoy_simulated_sandbox"
    is_simulated = True

    def verify(self, clean_id: str, id_type: str) -> Dict[str, Any]:
        format_ok = id_type in ("nid", "bc", "passport", "uhid")
        return {
            "provider": self.name,
            "simulated": True,
            "verification_mode": "simulated_format_only",
            "identity_type": id_type,
            "format_valid": format_ok,
            "live_verified": False,
            "note": "Format check only; live Porichoy API integration is not configured.",
        }


def get_identity_provider() -> IdentityVerificationProvider:
    settings = get_settings()
    if settings.IDENTITY_PROVIDER == "simulated":
        return SimulatedPorichoyProvider()
    raise RuntimeError(
        f"Unsupported identity provider '{settings.IDENTITY_PROVIDER}'. Configure a live Porichoy adapter."
    )


def verify_porichoy_sandbox(clean_id: str, id_type: str) -> Dict[str, Any]:
    return get_identity_provider().verify(clean_id, id_type)
