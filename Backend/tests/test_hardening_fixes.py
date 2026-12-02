"""Regression tests for the hardening pass: proxy-aware rate limiting, bounded limiter memory,
per-user write limits, required admin reasons, error handling, and public-response privacy."""
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings, settings
from app.db import get_db
from app.logging_config import recent_errors
from app.main import app
from app.schemas.admin import AdminStationEditDTO
from app.schemas.stations import PendingStationResponse
from app.services import rate_limit
from app.services.rate_limit import SlidingWindowRateLimiter, client_ip, rate_limiter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_maintenance  # noqa: E402


@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    rate_limiter.reset()
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c, mock_db
    app.dependency_overrides.clear()
    rate_limiter.reset()


def _request(peer: str, xff: str | None = None):
    headers = {"x-forwarded-for": xff} if xff else {}
    return SimpleNamespace(client=SimpleNamespace(host=peer), headers=headers)


def test_forwarded_for_ignored_without_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_ips", "")
    assert client_ip(_request("203.0.113.9", "10.0.0.1")) == "203.0.113.9"


def test_forwarded_for_used_only_behind_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "trusted_proxy_ips", "10.1.1.1, 10.1.1.2")
    # Client-supplied junk on the left is ignored; the rightmost non-proxy hop is the real client
    req = _request("10.1.1.1", "6.6.6.6, 196.188.1.20, 10.1.1.2")
    assert client_ip(req) == "196.188.1.20"
    # A direct (untrusted) peer cannot choose its own IP
    assert client_ip(_request("196.188.1.20", "1.2.3.4")) == "196.188.1.20"


def test_spoofed_forwarded_for_cannot_bypass_public_limit(client, monkeypatch):
    c, mock_db = client
    mock_db.scalars.return_value.all.return_value = []
    monkeypatch.setattr(settings, "trusted_proxy_ips", "")
    monkeypatch.setattr(settings, "rate_limit_public_map_per_min", 3)
    from app.services.cache_service import public_cache

    public_cache.clear()
    codes = [
        c.get("/api/fuel-types", headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code
        for i in range(5)
    ]
    assert codes == [200, 200, 200, 429, 429]


def test_rate_limiter_memory_is_bounded():
    limiter = SlidingWindowRateLimiter(max_keys=100)
    for i in range(1000):
        limiter.check("public_map", f"ip:fake-{i}", limit=5, window_seconds=60)
    assert limiter.tracked_keys() <= 101


def test_write_endpoints_have_per_minute_limit(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(settings, "rate_limit_write_per_min", 1)
    body = {"station_id": str(uuid.uuid4()), "availability": "available", "user_lat": 9.0, "user_lng": 38.7}
    first = c.post("/api/reports", json=body)
    second = c.post("/api/reports", json=body)
    assert first.status_code == 401  # passes the limiter, then fails auth
    assert second.status_code == 429
    assert "Retry-After" in second.headers


def test_admin_router_is_rate_limited(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(settings, "rate_limit_admin_per_min", 1)
    monkeypatch.setattr(settings, "admin_api_key", "")
    assert c.get("/api/admin/dashboard").status_code == 403
    assert c.get("/api/admin/dashboard").status_code == 429


def test_removed_duplicate_endpoints_are_gone(client):
    c, _ = client
    assert c.post("/api/auth/login", json={"email": "a@b.c", "password": "x" * 8}).status_code in (404, 405)
    assert c.post("/api/auth/register", json={"email": "a@b.c", "password": "x" * 8}).status_code in (404, 405)
    paths = {getattr(r, "path", "") for r in app.routes}
    assert "/api/admin/sync" not in paths
    assert "/api/admin/sync-logs" not in paths
    assert "/api/admin/duplicates/{candidate_id}/merge" not in paths
    assert "/api/admin/duplicates/{candidate_id}/dismiss" not in paths


def test_station_edit_rejects_verification_changes_and_half_coordinates():
    with pytest.raises(ValueError):
        AdminStationEditDTO(verification_status="verified", reason="ok then")
    with pytest.raises(ValueError):
        AdminStationEditDTO(lat=9.0, reason="move it")
    AdminStationEditDTO(lat=9.0, lng=38.7, reason="move it")


def test_public_pending_response_hides_contributor():
    assert "added_by" not in PendingStationResponse.model_fields


def test_reward_defaults_match_reputation_spec():
    s = Settings(_env_file=None)
    assert (s.trust_reward_fuel_corroborated, s.trust_reward_queue_corroborated) == (0.02, 0.01)
    assert (s.trust_reward_station_verified, s.trust_reward_station_confirm) == (0.05, 0.03)
    assert not hasattr(s, "enforce_trust_gates")


def test_unhandled_error_is_generic_and_recorded(client, monkeypatch):
    c, mock_db = client
    from app.services.cache_service import public_cache
    from app.logging_config import configure_logging

    configure_logging()
    public_cache.clear()
    mock_db.scalars.side_effect = ValueError("password=hunter2 in some driver message")
    res = c.get("/api/fuel-types")
    assert res.status_code == 500
    assert res.json() == {"detail": "Internal server error."}
    assert "hunter2" not in res.text
    latest = recent_errors.snapshot()[0]
    assert latest["exception"] == "ValueError"
    assert "hunter2" not in latest["message"]


def test_unconfigured_database_returns_503(monkeypatch):
    app.dependency_overrides.clear()
    import app.db as db_module

    import app.main as main_module

    # Never connect to a real database in this test
    monkeypatch.setattr(main_module, "init_db", lambda: None)
    monkeypatch.setattr(main_module, "close_db", lambda: None)
    monkeypatch.setattr(db_module, "_SessionLocal", None)
    with TestClient(app, raise_server_exceptions=False) as c:
        assert c.get("/ready").status_code == 503


def test_maintenance_commits_each_batch():
    db = MagicMock()
    db.scalars.return_value.all.side_effect = [[uuid.uuid4()] * 3, [uuid.uuid4()] * 3, []]
    db.execute.return_value.rowcount = 3
    deleted = run_maintenance.delete_reports_in_batches(db, retention_days=30, batch_size=3)
    assert deleted == 6
    assert db.commit.call_count == 2
