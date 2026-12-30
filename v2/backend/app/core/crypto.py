from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any, Dict, Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings


def _derive_key(secret: str) -> bytes:
    return hashlib.sha256(secret.encode("utf-8")).digest()


def _get_active_key() -> tuple[str, bytes]:
    s = get_settings()
    kid = s.ACTIVE_ENCRYPTION_KEY_ID
    secret = s.ENCRYPTION_KEY_RING.get(kid, s.FIELD_ENCRYPTION_KEY)
    return kid, _derive_key(secret)


def _get_key_by_id(kid: str) -> bytes:
    s = get_settings()
    if kid in s.ENCRYPTION_KEY_RING:
        return _derive_key(s.ENCRYPTION_KEY_RING[kid])
    return _derive_key(s.FIELD_ENCRYPTION_KEY)


def encrypt_field(plaintext: Optional[str]) -> str:
    """Encrypts PII/PHI using AES-256-GCM with key-ring version tag (v2:<kid>:<nonce>:<ct>)."""
    if plaintext is None or plaintext == "":
        return ""
    kid, key = _get_active_key()
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), associated_data=kid.encode("utf-8"))
    n_b64 = base64.urlsafe_b64encode(nonce).decode("ascii")
    c_b64 = base64.urlsafe_b64encode(ct).decode("ascii")
    return f"v2:{kid}:{n_b64}:{c_b64}"


def decrypt_field(ciphertext: Optional[str]) -> str:
    """Decrypts v2 (key-ring) or legacy v1 AES-256-GCM ciphertexts."""
    if not ciphertext:
        return ""
    if ciphertext.startswith("v2:"):
        parts = ciphertext.split(":", 3)
        if len(parts) != 4:
            return ""
        _, kid, n_b64, c_b64 = parts
        key = _get_key_by_id(kid)
        aesgcm = AESGCM(key)
        nonce = base64.urlsafe_b64decode(n_b64.encode("ascii"))
        ct = base64.urlsafe_b64decode(c_b64.encode("ascii"))
        return aesgcm.decrypt(nonce, ct, associated_data=kid.encode("utf-8")).decode("utf-8")
    if ciphertext.startswith("v1:"):
        _, n_b64, c_b64 = ciphertext.split(":", 2)
        key = _derive_key(get_settings().FIELD_ENCRYPTION_KEY)
        aesgcm = AESGCM(key)
        nonce = base64.urlsafe_b64decode(n_b64.encode("ascii"))
        ct = base64.urlsafe_b64decode(c_b64.encode("ascii"))
        return aesgcm.decrypt(nonce, ct, associated_data=None).decode("utf-8")
    return ciphertext


def rotate_ciphertext(ciphertext: Optional[str]) -> str:
    """Re-encrypts a ciphertext under the currently active key_id if it uses an older key."""
    if not ciphertext:
        return ""
    active_kid = get_settings().ACTIVE_ENCRYPTION_KEY_ID
    if ciphertext.startswith(f"v2:{active_kid}:"):
        return ciphertext
    plain = decrypt_field(ciphertext)
    return encrypt_field(plain)


def key_ring_status() -> Dict[str, Any]:
    s = get_settings()
    return {
        "cipher": "AES-256-GCM",
        "format": "v2:<key_id>:<nonce>:<ciphertext>",
        "active_key_id": s.ACTIVE_ENCRYPTION_KEY_ID,
        "available_key_ids": sorted(s.ENCRYPTION_KEY_RING.keys()),
        "rotation_supported": True,
    }


def blind_index(value: str) -> str:
    """Deterministic HMAC-SHA256 blind index for exact lookup on encrypted identifiers."""
    normalized = value.strip().lower()
    key = get_settings().FIELD_ENCRYPTION_KEY.encode("utf-8")
    return hmac.new(key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_otp(otp: str, salt: str = "") -> str:
    """One-way HMAC-SHA256 hash for consent OTPs so OTPs are never stored in plaintext."""
    key = get_settings().QR_SIGNING_SECRET.encode("utf-8")
    return hmac.new(key, f"{salt}:{otp.strip()}".encode("utf-8"), hashlib.sha256).hexdigest()


def verify_otp_hash(otp: str, stored_hash: str, salt: str = "") -> bool:
    return hmac.compare_digest(hash_otp(otp, salt), stored_hash)


def sign_qr_payload(payload: Dict[str, Any]) -> str:
    secret = get_settings().QR_SIGNING_SECRET.encode("utf-8")
    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64_body = base64.urlsafe_b64encode(body).decode("ascii").rstrip("=")
    sig = hmac.new(secret, b64_body.encode("ascii"), hashlib.sha256).digest()
    b64_sig = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"CHCS2.{b64_body}.{b64_sig}"


def verify_qr_payload(token: str) -> Optional[Dict[str, Any]]:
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
        exp = decoded.get("exp")
        if exp is not None and float(exp) < time.time():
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
