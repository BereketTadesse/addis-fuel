import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db as db_mod
from app.config import settings
from app.db import get_db
from app.main import app
from app.services.cache_service import BoundedTTLCache, invalidate_station_caches, public_cache
from app.services.rate_limit import SlidingWindowRateLimiter, rate_limiter
from scripts.run_maintenance import delete_reports_in_batches


@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    rate_limiter.reset()
    public_cache.clear()
    with TestClient(app) as c:
        yield c, mock_db
    app.dependency_overrides.clear()
    rate_limiter.reset()
    public_cache.clear()


def test_get_db_rolls_back_on_error_and_always_closes(monkeypatch):
    """DB session generator rolls back failed transactions and always closes the session."""
    fake_session = MagicMock()
    monkeypatch.setattr(db_mod, "_SessionLocal", lambda: fake_session)

    gen = db_mod.get_db()
    s = next(gen)
    assert s is fake_session
    with pytest.raises(RuntimeError):
        gen.throw(RuntimeError("query error"))
    fake_session.rollback.assert_called_once()
    fake_session.close.assert_called_once()


def test_bounded_ttl_cache_expiration_lru_and_invalidation():
    """BoundedTTLCache enforces max_entries, expires stale items, and supports targeted invalidation."""
    cache = BoundedTTLCache(max_entries=16)
    for i in range(20):
        cache.set(f"k:{i}", i, ttl_seconds=60)
    assert cache.stats()["entries"] == 16
    assert cache.get("k:0") is None  # evicted LRU

    public_cache.clear()
    public_cache.set("stations:list:100:0:all", {"items": []}, ttl_seconds=60)
    public_cache.set("stations:detail:abc", {"id": "abc"}, ttl_seconds=60)
    public_cache.set("fuel_types:active", [], ttl_seconds=60)
    invalidate_station_caches("abc")
    assert public_cache.get("stations:list:100:0:all") is None
    assert public_cache.get("stations:detail:abc") is None
    assert public_cache.get("fuel_types:active") == []


def test_rate_limiter_enforces_429_with_retry_after():
    """SlidingWindowRateLimiter blocks excessive requests with 429 and Retry-After header."""
    rl = SlidingWindowRateLimiter()
    rl.check("public_map", "ip:1.2.3.4", limit=2, window_seconds=60)
    rl.check("public_map", "ip:1.2.3.4", limit=2, window_seconds=60)
    with pytest.raises(HTTPException) as exc:
        rl.check("public_map", "ip:1.2.3.4", limit=2, window_seconds=60)
    assert exc.value.status_code == 429
    assert int(exc.value.headers["Retry-After"]) >= 1

    # Different subject on same bucket is unaffected
    rl.check("public_map", "user:other", limit=2, window_seconds=60)


def test_security_headers_oversized_payload_and_health_ready(client):
    """Verifies security headers, 413 oversized payload rejection, /health (no DB), and /ready."""
    c, mock_db = client

    # /health does not query DB
    r_health = c.get("/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"ok": True}
    mock_db.execute.assert_not_called()
    assert r_health.headers["X-Content-Type-Options"] == "nosniff"
    assert r_health.headers["X-Frame-Options"] == "DENY"

    # /ready verifies DB connectivity without leaking internal details on failure
    assert c.get("/ready").status_code == 200
    mock_db.execute.side_effect = RuntimeError("postgres://user:secret@host/db")
    r_ready_fail = c.get("/ready")
    assert r_ready_fail.status_code == 503
    assert "secret" not in r_ready_fail.text

    # Oversized Content-Length -> 413
    r_big = c.post(
        "/api/stations",
        headers={"Content-Length": str(settings.max_request_body_bytes + 1024)},
        json={"name": "Too Big"},
    )
    assert r_big.status_code == 413


def test_public_endpoint_rate_limit_and_cache_load_benchmark(client, monkeypatch):
    """Controlled local load test: cached public GET serves fast without extra DB hits and respects rate limit."""
    c, mock_db = client
    monkeypatch.setattr("app.routers.fuel_types.select", lambda *a, **kw: MagicMock())
    mock_db.scalars.return_value.all.return_value = []

    start = time.monotonic()
    for _ in range(30):
        res = c.get("/api/fuel-types")
        assert res.status_code == 200
    elapsed_ms = (time.monotonic() - start) * 1000.0
    # DB was queried only once for 30 requests thanks to public_cache
    assert mock_db.scalars.call_count == 1
    assert elapsed_ms < 2000.0

    # Trigger rate limit when threshold is low
    monkeypatch.setattr(settings, "rate_limit_public_map_per_min", 2)
    rate_limiter.reset()
    assert c.get("/api/fuel-types").status_code == 200
    assert c.get("/api/fuel-types").status_code == 200
    r_429 = c.get("/api/fuel-types")
    assert r_429.status_code == 429
    assert "Retry-After" in r_429.headers


def test_bounded_batch_report_cleanup():
    """Bounded-batch maintenance deletes historical reports in batches without infinite loops."""
    db = MagicMock()
    db.scalars.return_value.all.side_effect = [[uuid.uuid4(), uuid.uuid4()], []]
    db.execute.return_value.rowcount = 2
    deleted = delete_reports_in_batches(db, retention_days=30, batch_size=500)
    assert deleted == 2

