from collections import OrderedDict
from collections.abc import Callable
import threading
import time
from typing import Any
from app.config import settings


class BoundedTTLCache:
    """Thread-safe, bounded LRU+TTL in-memory cache with per-key stampede protection."""

    def __init__(self, max_entries: int = 512) -> None:
        self._max_entries = max(16, max_entries)
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.RLock()
        self._key_locks: dict[str, threading.Lock] = {}

    def _get_key_lock(self, key: str) -> threading.Lock:
        with self._lock:
            lock = self._key_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._key_locks[key] = lock
            return lock

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires_at, value = item
            if now >= expires_at:
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return value

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        expires_at = time.monotonic() + ttl_seconds
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                evicted_key, _ = self._store.popitem(last=False)
                self._key_locks.pop(evicted_key, None)

    def get_or_set(self, key: str, ttl_seconds: int, loader: Callable[[], Any]) -> Any:
        hit = self.get(key)
        if hit is not None:
            return hit
        key_lock = self._get_key_lock(key)
        with key_lock:
            hit = self.get(key)
            if hit is not None:
                return hit
            val = loader()
            self.set(key, val, ttl_seconds)
            return val

    def invalidate_prefix(self, prefix: str) -> int:
        with self._lock:
            keys = [k for k in self._store if k.startswith(prefix)]
            for k in keys:
                self._store.pop(k, None)
            return len(keys)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self._key_locks.clear()

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"entries": len(self._store), "max_entries": self._max_entries}


public_cache = BoundedTTLCache(max_entries=settings.cache_max_entries)


def invalidate_station_caches(station_id: str | None = None) -> None:
    """Targeted invalidation after station, report, duplicate, or sync mutations."""
    public_cache.invalidate_prefix("stations:list:")
    public_cache.invalidate_prefix("stations:nearby:")
    if station_id:
        public_cache.invalidate_prefix(f"stations:detail:{station_id}")
        public_cache.invalidate_prefix(f"stations:status:{station_id}")
    else:
        public_cache.invalidate_prefix("stations:detail:")
        public_cache.invalidate_prefix("stations:status:")

