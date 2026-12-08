"""Regression tests for the code-review fixes: profile phone conflicts, middleware error handling
and streaming size limit, local-day boundaries, single JWT verification, sync start guard,
audit actor types and anonymised reports."""
import asyncio
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.middleware.security import SecurityHeadersAndSizeLimitMiddleware
from app.models import FuelReport, Profile, StationFuel, UserRole
from app.schemas.auth import ProfileUpdateDTO
from app.services import auth_service, osm_import, reporting_service
from app.services.audit_service import record_audit_log
from app.timeutils import local_day_start


# ---------- #1 phone number conflicts ----------

def _integrity_error():
    return IntegrityError("INSERT", {}, Exception("duplicate key uq_profiles_phone_number"))


def test_new_profile_with_taken_phone_is_rejected_with_409():
    db = MagicMock()
    db.get.return_value = None
    db.execute.side_effect = _integrity_error()

    claims = {"sub": str(uuid.uuid4()), "phone": "+251911223344"}
    with pytest.raises(HTTPException) as exc:
        auth_service.get_or_create_profile(db, claims)

    assert exc.value.status_code == 409
    db.rollback.assert_called_once()
    db.commit.assert_not_called()


def test_is_phone_available_checks_existing_profile():
    db = MagicMock()
    db.scalar.return_value = None
    assert auth_service.is_phone_available(db, "+251911223344") is True

    db.scalar.return_value = uuid.uuid4()
    assert auth_service.is_phone_available(db, "+251911223344") is False


def test_profile_update_with_taken_phone_returns_409():
    db = MagicMock()
    db.commit.side_effect = _integrity_error()
    profile = Profile(id=uuid.uuid4(), display_name="A", role=UserRole.DRIVER.value)

    with pytest.raises(HTTPException) as exc:
        auth_service.update_profile(db, profile, ProfileUpdateDTO(phone_number="+251911223344"))

    assert exc.value.status_code == 409
    db.rollback.assert_called_once()


# ---------- #6 / #7 middleware ----------

def _middleware_app():
    test_app = FastAPI()
    test_app.add_middleware(SecurityHeadersAndSizeLimitMiddleware, max_body_bytes=100)
    test_app.add_middleware(
        CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["*"]
    )

    @test_app.get("/boom")
    def boom():
        raise ValueError("secret detail")

    @test_app.get("/nodb")
    def nodb():
        raise RuntimeError("DATABASE_URL is not configured.")

    @test_app.post("/echo")
    async def echo(payload: dict):
        return payload

    return test_app


def test_unhandled_error_is_generic_json_with_cors_headers():
    with TestClient(_middleware_app(), raise_server_exceptions=False) as c:
        r = c.get("/boom", headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 500
    assert r.json() == {"detail": "Internal server error."}
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert r.headers["x-content-type-options"] == "nosniff"


def test_missing_database_returns_503():
    with TestClient(_middleware_app(), raise_server_exceptions=False) as c:
        assert c.get("/nodb").status_code == 503


def test_chunked_body_over_limit_is_rejected_without_content_length():
    def chunks():
        yield b'{"a": "'
        yield b"x" * 500
        yield b'"}'

    with TestClient(_middleware_app(), raise_server_exceptions=False) as c:
        r = c.post("/echo", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_small_body_passes_and_gets_security_headers():
    with TestClient(_middleware_app()) as c:
        r = c.post("/echo", json={"a": 1})
    assert r.status_code == 200
    assert r.json() == {"a": 1}
    assert r.headers["x-frame-options"] == "DENY"


# ---------- local day boundaries ----------

def test_local_day_start_uses_addis_midnight(monkeypatch):
    monkeypatch.setattr(settings, "app_timezone", "Africa/Addis_Ababa")
    # 22:30 UTC on Dec 7 is 01:30 on Dec 8 in Addis: the day started at 21:00 UTC on Dec 7
    now = datetime(2026, 12, 7, 22, 30, tzinfo=timezone.utc)
    assert local_day_start(now) == datetime(2026, 12, 7, 21, 0, tzinfo=timezone.utc)
    # 20:00 UTC on Dec 7 is still Dec 7 in Addis
    now = datetime(2026, 12, 7, 20, 0, tzinfo=timezone.utc)
    assert local_day_start(now) == datetime(2026, 12, 6, 21, 0, tzinfo=timezone.utc)


# ---------- JWT verified once per request ----------

def test_request_token_is_verified_once_and_failures_are_cached(monkeypatch):
    calls = []

    def fake_verify(token, *, log_failures=True):
        calls.append(token)
        if token == "bad":
            raise HTTPException(status_code=401, detail="Invalid access token.")
        return {"sub": "abc"}

    monkeypatch.setattr(auth_service, "verify_supabase_jwt", fake_verify)
    request = MagicMock()
    request.state = type("State", (), {})()

    assert auth_service.verify_request_token(request, "good", log_failures=False) == {"sub": "abc"}
    assert auth_service.verify_request_token(request, "good") == {"sub": "abc"}
    assert calls == ["good"]

    for _ in range(2):
        with pytest.raises(HTTPException):
            auth_service.verify_request_token(request, "bad")
    assert calls == ["good", "bad"]


# ---------- #5 sync start guard ----------

def test_sync_start_refuses_when_advisory_lock_is_held(monkeypatch):
    db = MagicMock()
    db.scalar.return_value = False  # pg_try_advisory_xact_lock -> not acquired

    @contextmanager
    def fake_scope():
        yield db

    monkeypatch.setattr(osm_import, "session_scope", fake_scope)
    with pytest.raises(RuntimeError, match="already running"):
        osm_import._start_sync_log("manual")
    db.add.assert_not_called()


def test_sync_db_work_runs_off_the_event_loop(monkeypatch):
    loop_thread = []

    def record_thread(*_a, **_k):
        import threading
        loop_thread.append(threading.current_thread())
        return uuid.uuid4()

    async def fake_fetch():
        return []

    monkeypatch.setattr(osm_import, "_start_sync_log", record_thread)
    monkeypatch.setattr(osm_import, "fetch_overpass_elements", fake_fetch)
    monkeypatch.setattr(
        osm_import,
        "_process_sync",
        lambda *_a: {"fetched": 0, "inserted": 0, "updated": 0, "skipped": 0, "duplicates": 0},
    )
    monkeypatch.setattr(osm_import, "invalidate_station_caches", lambda: None)

    import threading
    res = asyncio.run(osm_import.run_osm_import("manual"))
    assert res["status"] == "success"
    assert loop_thread and loop_thread[0] is not threading.main_thread()


# ---------- audit actor type ----------

def test_audit_actor_type_distinguishes_api_key_from_admin():
    db = MagicMock()
    admin = Profile(id=uuid.uuid4())
    assert record_audit_log(db, admin_profile=admin, action="a", entity_type="e").actor_type == "admin"
    assert record_audit_log(db, admin_profile=None, action="a", entity_type="e").actor_type == "api_key"
    assert (
        record_audit_log(db, admin_profile=None, action="a", entity_type="e", actor_type="system").actor_type
        == "system"
    )


# ---------- #3 reports of deleted users ----------

def test_invalidating_report_of_deleted_user_skips_penalty(monkeypatch):
    db = MagicMock()
    sf = StationFuel(id=uuid.uuid4(), station_id=uuid.uuid4(), current_status="unknown", queue_status="unknown")
    report = FuelReport(id=uuid.uuid4(), station_fuel_id=sf.id, user_id=None, is_valid=True)
    report.station_fuel = sf
    db.get.return_value = report
    penalties = []
    monkeypatch.setattr(reporting_service, "apply_trust_adjustment", lambda *a, **k: penalties.append(k))
    monkeypatch.setattr(reporting_service, "recompute_station_fuel_state", lambda *a, **k: sf)
    monkeypatch.setattr(reporting_service, "invalidate_station_caches", lambda *_a: None)

    res = reporting_service.invalidate_report_service(db, report.id, apply_penalty=True, reason_note="spam")

    assert res["penalty_applied"] is False
    assert penalties == []
