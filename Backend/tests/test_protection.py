import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.dependencies.auth import verify_supabase_jwt
from app.models import Profile
from app.services.protection import (
    require_trust,
    validate_confirmation_gps,
    validate_report_proximity,
)


def test_default_protection_config():
    assert settings.initial_trust_score == 0.5
    assert settings.daily_report_limit == 10
    assert settings.report_cooldown_seconds == 60
    assert settings.same_station_fuel_cooldown_minutes == 15
    assert settings.daily_station_submit_limit == 2
    assert settings.report_retention_days == 30


def test_jwt_rejects_anonymous_and_expired_tokens(monkeypatch):
    secret = "test-super-secret-jwt-key-32-chars-min"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "")

    now = datetime.now(timezone.utc)
    anon_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "is_anonymous": True,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        verify_supabase_jwt(anon_token)
    assert exc.value.status_code == 403

    expired_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "is_anonymous": False,
            "exp": now - timedelta(minutes=5),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc2:
        verify_supabase_jwt(expired_token)
    assert exc2.value.status_code == 401

    valid_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "is_anonymous": False,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    claims = verify_supabase_jwt(valid_token)
    assert claims["is_anonymous"] is False


def test_trust_gate_and_gps_proximity():
    low_profile = Profile(id=uuid.uuid4(), trust_score=0.1, role="driver", is_banned=False)
    with pytest.raises(HTTPException) as exc:
        require_trust(low_profile, settings.min_trust_for_report, "reporting")
    assert exc.value.status_code == 403

    # Report proximity (>500m rejected)
    with pytest.raises(HTTPException) as exc2:
        validate_report_proximity(9.0108, 38.7613, 9.0300, 38.7800)
    assert exc2.value.status_code == 403

    # Confirmation GPS accuracy (>50m rejected) & distance (>100m rejected)
    with pytest.raises(HTTPException) as exc3:
        validate_confirmation_gps(9.0108, 38.7613, 9.0108, 38.7613, 80.0)
    assert exc3.value.status_code == 422

    with pytest.raises(HTTPException) as exc4:
        validate_confirmation_gps(9.0108, 38.7613, 9.0150, 38.7650, 15.0)
    assert exc4.value.status_code == 403

