import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.db import get_db
from app.main import app
from app.models import Profile


@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as c:
        yield c, mock_db
    app.dependency_overrides.clear()


def _make_jwt(secret: str, sub: str, is_anonymous: bool = False, exp_delta_min: int = 10) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "aud": "authenticated",
            "iss": "https://demo-project.supabase.co/auth/v1",
            "is_anonymous": is_anonymous,
            "exp": now + timedelta(minutes=exp_delta_min),
        },
        secret,
        algorithm="HS256",
    )


def test_health_is_public(client):
    c, _ = client
    res = c.get("/health")
    assert res.status_code == 200
    assert res.json() == {"ok": True}


def test_protected_endpoints_reject_guests_without_token(client):
    c, _ = client
    assert c.get("/api/auth/me").status_code == 401
    assert c.patch("/api/auth/me", json={"display_name": "Abebe"}).status_code == 401
    assert (
        c.post(
            "/api/stations",
            json={"name": "Test Station", "lat": 9.01, "lng": 38.76},
        ).status_code
        == 401
    )
    assert (
        c.post(
            "/api/reports",
            json={
                "station_id": str(uuid.uuid4()),
                "fuel_code": "petrol",
                "availability": "available",
                "user_lat": 9.01,
                "user_lng": 38.76,
            },
        ).status_code
        == 401
    )


def test_auth_me_returns_profile_and_rejects_banned_or_role_tampering(client, monkeypatch):
    c, mock_db = client
    secret = "test-super-secret-jwt-key-32-chars-min"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    uid = uuid.uuid4()
    now = datetime.now(timezone.utc)
    profile = Profile(
        id=uid,
        display_name="Abebe K.",
        role="driver",
        trust_score=0.5,
        is_banned=False,
        created_at=now,
        updated_at=now,
    )
    mock_db.get.return_value = profile

    token = _make_jwt(secret, str(uid))
    headers = {"Authorization": f"Bearer {token}"}

    # GET /api/auth/me succeeds for registered user
    me = c.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["trust_score"] == 0.5
    assert me.json()["role"] == "driver"

    # PATCH /api/auth/me rejects attempts to modify role, trust_score, or is_banned
    tamper = c.patch("/api/auth/me", headers=headers, json={"display_name": "Abebe", "role": "admin"})
    assert tamper.status_code == 422

    # PATCH /api/auth/me allows updating display_name
    ok_patch = c.patch("/api/auth/me", headers=headers, json={"display_name": "Abebe Kebede"})
    assert ok_patch.status_code == 200
    assert ok_patch.json()["display_name"] == "Abebe Kebede"

    # Non-admin driver cannot access admin endpoints
    admin_res = c.post(f"/api/admin/users/{uid}/ban", headers=headers)
    assert admin_res.status_code == 403

    # Banned user is rejected on PATCH /api/auth/me
    profile.is_banned = True
    banned_res = c.patch("/api/auth/me", headers=headers, json={"display_name": "Blocked"})
    assert banned_res.status_code == 403



def test_openapi_auth_routes_registered(client):
    routes = app.openapi()["paths"].keys()
    assert "/api/auth/me" in routes
