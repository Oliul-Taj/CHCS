from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any, Dict, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def _derive_aes_key(secret: str) -> bytes:
    """Derives a 256-bit (32-byte) AES key using SHA-256."""
    return hashlib.sha256(secret.encode("utf-8")).digest()


def encrypt_field(plaintext: Optional[str]) -> Optional[str]:
    """AES-256-GCM authenticated encryption for PDPA 2026 PII/PHI fields at rest.

    Format: ``v2gcm:<base64(nonce[12] + ciphertext + tag[16])>``
    """
    if plaintext is None or plaintext == "":
        return plaintext
    if plaintext.startswith("v2gcm:"):
        return plaintext
    key = _derive_aes_key(get_settings().FIELD_ENCRYPTION_KEY)
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    token = base64.urlsafe_b64encode(nonce + ct).decode("ascii")
    return f"v2gcm:{token}"


def decrypt_field(ciphertext: Optional[str]) -> Optional[str]:
    """Decrypts AES-256-GCM encrypted fields. Passes legacy plaintext through safely."""
    if ciphertext is None or ciphertext == "":
        return ciphertext
    if not ciphertext.startswith("v2gcm:"):
        return ciphertext
    key = _derive_aes_key(get_settings().FIELD_ENCRYPTION_KEY)
    aesgcm = AESGCM(key)
    raw = base64.urlsafe_b64decode(ciphertext[len("v2gcm:") :].encode("ascii"))
    nonce, ct = raw[:12], raw[12:]
    return aesgcm.decrypt(nonce, ct, None).decode("utf-8")


def blind_index(value: Optional[str]) -> Optional[str]:
    """HMAC-SHA256 blind index for exact lookup on encrypted PII (e.g. NID, phone)."""
    if value is None or value == "":
        return None
    normalized = value.strip().upper().replace(" ", "")
    key = get_settings().FIELD_ENCRYPTION_KEY.encode("utf-8")
    return hmac.new(key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def sign_qr_payload(payload: Dict[str, Any]) -> str:
    """Produces a compact HMAC-SHA256 signed token suitable for QR codes."""
    secret = get_settings().QR_SIGNING_SECRET.encode("utf-8")
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_body = base64.urlsafe_b64encode(body).decode("ascii").rstrip("=")
    sig = hmac.new(secret, b64_body.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"CHCS2.{b64_body}.{b64_sig}"


def verify_qr_payload(token: str) -> Optional[Dict[str, Any]]:
    """Verifies a signed QR token and returns its decoded dictionary, or None."""
    try:
        parts = token.strip().split(".")
        if len(parts) != 3 or parts[0] != "CHCS2":
            return None
        _, b64_body, b64_sig = parts
        secret = get_settings().QR_SIGNING_SECRET.encode("utf-8")
        expected = hmac.new(secret, b64_body.encode("ascii"), hashlib.sha256).digest()
        expected_b64 = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
        if not hmac.compare_digest(expected_b64, b64_sig):
            return None
        padded = b64_body + "=" * (-len(b64_body) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        # Enforce signed expiration claim if present
        exp = decoded.get("exp")
        if exp is not None:
            import time
            if float(exp) < time.time():
                return None
        return decoded
    except Exception:
        return None


def mask_sensitive(value: Optional[str], visible_end: int = 4) -> str:
    if not value:
        return ""
    if len(value) <= visible_end:
        return "*" * len(value)
    return "*" * (len(value) - visible_end) + value[-visible_end:]
