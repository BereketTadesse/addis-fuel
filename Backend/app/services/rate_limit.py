from collections import deque
import logging
import math
import threading
import time
from fastapi import HTTPException, Request
from app.config import settings
from app.services.auth_service import verify_request_token

logger = logging.getLogger("addis_fuel.security")


class SlidingWindowRateLimiter:
    """Lightweight in-memory sliding-window rate limiter (per worker process).

    Memory is bounded: empty windows are dropped, and once more than `max_keys` subjects are
    tracked, idle subjects are swept (and as a last resort the oldest are evicted), so a client
    cycling through fake identities cannot grow memory without limit.
    """

    def __init__(self, max_keys: int = 50000) -> None:
        self._events: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()
        self._max_keys = max(100, max_keys)

    def _sweep(self, now: float, window_seconds: int) -> None:
        cutoff = now - window_seconds
        stale = [k for k, q in self._events.items() if not q or q[-1] <= cutoff]
        for k in stale:
            self._events.pop(k, None)
        overflow = len(self._events) - self._max_keys
        if overflow > 0:
            # Evict the subjects whose latest request is oldest
            oldest = sorted(self._events.items(), key=lambda kv: kv[1][-1])[:overflow]
            for k, _ in oldest:
                self._events.pop(k, None)

    def check(self, bucket: str, subject: str, limit: int, window_seconds: int = 60) -> None:
        if limit <= 0:
            return
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, subject)
        with self._lock:
            q = self._events.get(key)
            if q is not None:
                while q and q[0] <= cutoff:
                    q.popleft()
            if q is not None and len(q) >= limit:
                retry_after = max(1, math.ceil(q[0] + window_seconds - now))
                logger.warning("rate_limited bucket=%s subject_kind=%s", bucket, subject.split(":", 1)[0])
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many requests. Try again in {retry_after}s.",
                    headers={"Retry-After": str(retry_after)},
                )
            if q is None:
                if len(self._events) >= self._max_keys:
                    self._sweep(now, window_seconds)
                q = deque()
                self._events[key] = q
            q.append(now)

    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._events)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


rate_limiter = SlidingWindowRateLimiter(max_keys=settings.rate_limit_max_tracked_keys)


def client_ip(request: Request) -> str:
    """Return the caller's IP, honouring X-Forwarded-For only behind a configured trusted proxy.

    Walks the forwarded chain from the right (the entries our own proxies appended) and returns
    the first address that is not one of our proxies. Without TRUSTED_PROXY_IPS the header is
    ignored entirely, because any client can send it.
    """
    peer = request.client.host if request.client else "unknown"
    trusted = settings.trusted_proxy_list
    if not trusted or peer not in trusted:
        return peer
    forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    for hop in reversed(forwarded):
        if hop not in trusted:
            return hop
    return peer


def _extract_subject(request: Request, prefer_user_id: bool) -> str:
    if prefer_user_id:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth.split(" ", 1)[1].strip()
            try:
                claims = verify_request_token(request, token, log_failures=False)
                sub = claims.get("sub")
                if sub:
                    return f"user:{sub}"
            except HTTPException:
                pass
    return f"ip:{client_ip(request)}"


def rate_limit_dependency(
    bucket: str,
    limit_getter,
    window_seconds: int = 60,
    prefer_user_id: bool = False,
):
    """FastAPI dependency enforcing configurable per-minute limits with Retry-After headers."""

    def _dependency(request: Request) -> None:
        limit = limit_getter() if callable(limit_getter) else int(limit_getter)
        subject = _extract_subject(request, prefer_user_id=prefer_user_id)
        rate_limiter.check(bucket, subject, limit=limit, window_seconds=window_seconds)

    return _dependency


def write_rate_limit(bucket: str):
    """Per-user limit for contribution endpoints (falls back to IP for unauthenticated callers)."""
    return rate_limit_dependency(
        bucket, lambda: settings.rate_limit_write_per_min, prefer_user_id=True
    )
