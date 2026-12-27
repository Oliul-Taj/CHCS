from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque
from typing import Optional

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class RateAndLockoutStore:
    """Rate limiter and login-failure lockout store.

    Uses Redis when REDIS_URL is configured and reachable; falls back cleanly to
    a thread-safe in-memory store for local development and unit tests.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rate_buckets: dict[str, deque[float]] = defaultdict(deque)
        self._login_failures: dict[str, deque[float]] = defaultdict(deque)
        self._lockouts: dict[str, float] = {}
        self._redis = self._init_redis()

    def _init_redis(self):
        redis_url = get_settings().REDIS_URL
        if not redis_url:
            return None
        try:
            import redis

            client = redis.Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=2)
            client.ping()
            return client
        except Exception as exc:
            logger.warning("Redis unavailable (%s); using in-memory rate/lockout fallback", exc)
            return None

    def allow_request(self, client_key: str, limit: int, window_seconds: int = 60) -> bool:
        if self._redis is not None:
            try:
                key = f"chcs:rl:{client_key}"
                count = self._redis.incr(key)
                if count == 1:
                    self._redis.expire(key, window_seconds)
                return int(count) <= limit
            except Exception:
                pass

        now = time.time()
        with self._lock:
            bucket = self._rate_buckets[client_key]
            while bucket and now - bucket[0] > window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def get_lockout_remaining(self, email: str) -> int:
        norm = email.lower().strip()
        if self._redis is not None:
            try:
                ttl = self._redis.ttl(f"chcs:lock:{norm}")
                return max(0, int(ttl)) if ttl and ttl > 0 else 0
            except Exception:
                pass

        now = time.time()
        with self._lock:
            until = self._lockouts.get(norm, 0.0)
            if until > now:
                return int(until - now) + 1
            self._lockouts.pop(norm, None)
            return 0

    def record_login_failure(
        self,
        email: str,
        max_failures: Optional[int] = None,
        lockout_seconds: Optional[int] = None,
    ) -> int:
        settings = get_settings()
        max_f = max_failures if max_failures is not None else settings.LOGIN_MAX_FAILURES
        lock_sec = lockout_seconds if lockout_seconds is not None else settings.LOGIN_LOCKOUT_SECONDS
        norm = email.lower().strip()

        if self._redis is not None:
            try:
                fkey = f"chcs:fail:{norm}"
                count = int(self._redis.incr(fkey))
                if count == 1:
                    self._redis.expire(fkey, lock_sec)
                if count >= max_f:
                    self._redis.setex(f"chcs:lock:{norm}", lock_sec, "1")
                return count
            except Exception:
                pass

        now = time.time()
        with self._lock:
            bucket = self._login_failures[norm]
            while bucket and now - bucket[0] > lock_sec:
                bucket.popleft()
            bucket.append(now)
            if len(bucket) >= max_f:
                self._lockouts[norm] = now + lock_sec
            return len(bucket)

    def clear_login_failures(self, email: str) -> None:
        norm = email.lower().strip()
        if self._redis is not None:
            try:
                self._redis.delete(f"chcs:fail:{norm}", f"chcs:lock:{norm}")
            except Exception:
                pass
        with self._lock:
            self._login_failures.pop(norm, None)
            self._lockouts.pop(norm, None)

    def reset(self) -> None:
        """Clears in-memory state (used by test fixtures)."""
        with self._lock:
            self._rate_buckets.clear()
            self._login_failures.clear()
            self._lockouts.clear()


rate_store = RateAndLockoutStore()
