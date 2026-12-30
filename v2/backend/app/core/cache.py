from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from typing import Any, Optional

import redis
import redis.asyncio as aioredis

from app.core.config import get_settings


class CacheManager:
    """Redis-backed cache with graceful degradation when Redis is unavailable."""

    def __init__(self) -> None:
        self._sync: Optional[redis.Redis] = None
        self._async: Optional[aioredis.Redis] = None
        self._fallback_store: dict[str, tuple[float, str]] = {}
        self._rl_fallback: dict[str, deque[float]] = defaultdict(deque)
        self._init_clients()

    def _init_clients(self) -> None:
        url = get_settings().REDIS_URL
        try:
            c = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5)
            c.ping()
            self._sync = c
            self._async = aioredis.from_url(url, decode_responses=True, socket_connect_timeout=0.5, socket_timeout=0.5)
        except Exception:
            self._sync = None
            self._async = None

    @property
    def redis_connected(self) -> bool:
        if not self._sync:
            return False
        try:
            return bool(self._sync.ping())
        except Exception:
            return False

    def get_json(self, key: str) -> Optional[Any]:
        if self._sync:
            try:
                raw = self._sync.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                pass
        entry = self._fallback_store.get(key)
        if entry and entry[0] > time.time():
            return json.loads(entry[1])
        return None

    def set_json(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        ttl_s = ttl or get_settings().CACHE_TTL_SECONDS
        raw = json.dumps(value, default=str)
        if self._sync:
            try:
                self._sync.setex(key, ttl_s, raw)
                return
            except Exception:
                pass
        self._fallback_store[key] = (time.time() + ttl_s, raw)

    async def aget_json(self, key: str) -> Optional[Any]:
        if self._async:
            try:
                raw = await self._async.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                pass
        return self.get_json(key)

    async def aset_json(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        ttl_s = ttl or get_settings().CACHE_TTL_SECONDS
        raw = json.dumps(value, default=str)
        if self._async:
            try:
                await self._async.setex(key, ttl_s, raw)
                return
            except Exception:
                pass
        self._fallback_store[key] = (time.time() + ttl_s, raw)

    def invalidate_prefix(self, prefix: str) -> None:
        if self._sync:
            try:
                keys = list(self._sync.scan_iter(match=f"{prefix}*"))
                if keys:
                    self._sync.delete(*keys)
            except Exception:
                pass
        for k in list(self._fallback_store.keys()):
            if k.startswith(prefix):
                self._fallback_store.pop(k, None)

    def allow_request(self, client_key: str, limit: int, window_seconds: int = 60) -> bool:
        """Distributed Redis sliding-window rate limiter (works across multiple API replicas)."""
        now = time.time()
        if self._sync:
            try:
                rkey = f"chcs:rl:{client_key}"
                pipe = self._sync.pipeline()
                pipe.zremrangebyscore(rkey, 0, now - window_seconds)
                pipe.zadd(rkey, {f"{now}:{time.perf_counter_ns()}": now})
                pipe.zcard(rkey)
                pipe.expire(rkey, window_seconds + 5)
                _, _, count, _ = pipe.execute()
                return int(count) <= limit
            except Exception:
                pass
        q = self._rl_fallback[client_key]
        while q and q[0] < now - window_seconds:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


cache = CacheManager()
