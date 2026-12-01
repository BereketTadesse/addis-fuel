import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.services.auth_service import verify_supabase_jwt
from app.schemas.auth import ProfileUpdateDTO


def test_verify_jwt_validates_signature_exp_aud_iss_and_rejects_anonymous(monkeypatch):
    secret = "test-super-secret-jwt-key-32-chars-min"
    supabase_url = "https://demo-project.supabase.co"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", supabase_url)

    now = datetime.now(timezone.utc)
    issuer = f"{supabase_url}/auth/v1"

    # Rejects anonymous token
    anon_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": issuer,
            "is_anonymous": True,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        verify_supabase_jwt(anon_token)
    assert exc.value.status_code == 403

    # Rejects expired token
    expired_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": issuer,
            "is_anonymous": False,
            "exp": now - timedelta(minutes=2),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc_exp:
        verify_supabase_jwt(expired_token)
    assert exc_exp.value.status_code == 401

    # Rejects wrong issuer
    wrong_iss_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "authenticated",
            "iss": "https://evil.example.com/auth/v1",
            "is_anonymous": False,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc_iss:
        verify_supabase_jwt(wrong_iss_token)
    assert exc_iss.value.status_code == 401

    # Rejects wrong audience
    wrong_aud_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "aud": "anon",
            "iss": issuer,
            "is_anonymous": False,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc_aud:
        verify_supabase_jwt(wrong_aud_token)
    assert exc_aud.value.status_code == 401

    # Accepts valid Google OAuth token
    uid = str(uuid.uuid4())
    valid_token = jwt.encode(
        {
            "sub": uid,
            "aud": "authenticated",
            "iss": issuer,
            "is_anonymous": False,
            "amr": [{"method": "oauth"}],
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )
    claims = verify_supabase_jwt(valid_token)
    assert claims["sub"] == uid


def test_profile_update_forbids_role_trust_and_ban_fields():
    ok = ProfileUpdateDTO(display_name="Abebe K.", phone_number="+251911223344")
    assert ok.display_name == "Abebe K."
    assert ok.phone_number == "+251911223344"

    # Rejects non-Ethiopian phone numbers
    with pytest.raises(ValidationError):
        ProfileUpdateDTO(phone_number="+14155551234")

    for forbidden in ({"role": "admin"}, {"trust_score": 1.0}, {"is_banned": False}):
        with pytest.raises(ValidationError):
            ProfileUpdateDTO(display_name="Abebe", **forbidden)

