from __future__ import annotations

import base64
import hashlib
import hmac
import os
import struct
import time


def generate_totp_secret() -> str:
    """Generates a 160-bit Base32 TOTP secret (RFC 6238)."""
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def _totp_at(secret: str, counter: int, digits: int = 6) -> str:
    padded = secret.upper() + "=" * (-len(secret) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{code_int % (10 ** digits):0{digits}d}"


def current_totp(secret: str, *, step: int = 30, now: float | None = None) -> str:
    t = time.time() if now is None else now
    return _totp_at(secret, int(t // step))


def verify_totp(
    secret: str,
    code: str,
    *,
    step: int = 30,
    window: int = 1,
    now: float | None = None,
) -> bool:
    clean = (code or "").strip().replace(" ", "")
    if not clean.isdigit() or len(clean) != 6:
        return False
    t = time.time() if now is None else now
    counter = int(t // step)
    for drift in range(-window, window + 1):
        if hmac.compare_digest(_totp_at(secret, counter + drift), clean):
            return True
    return False
