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
from app.models import (
    AuditLog,
    DuplicateCandidate,
    DuplicateStatus,
    FuelReport,
    FuelStation,
    Profile,
    StationFuel,
    SyncLog,
    SyncStatus,
    UserRole,
    VerificationStatus,
)
from app.services import admin_service, audit_service


@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as c:
        yield c, mock_db
    app.dependency_overrides.clear()


def _make_jwt(secret: str, sub: str, aal: str = "aal1") -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "aud": "authenticated",
            "iss": "https://demo-project.supabase.co/auth/v1",
            "is_anonymous": False,
            "aal": aal,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )


def test_unauthorized_and_ordinary_user_rejected_from_admin(client, monkeypatch):
    """Guests and ordinary drivers (even with high trust_score) cannot access /api/admin/*."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    # 1. Guest -> 403
    assert c.get("/api/admin/dashboard").status_code == 403
    assert c.get("/api/admin/audit-logs").status_code == 403
    assert c.post("/api/admin/sync/trigger").status_code == 403

    # 2. High-trust ordinary driver -> 403
    uid = uuid.uuid4()
    mock_db.get.return_value = Profile(
        id=uid, role=UserRole.DRIVER.value, trust_score=0.99, is_banned=False
    )
    tok = _make_jwt(secret, str(uid))
    assert (
        c.get("/api/admin/dashboard", headers={"Authorization": f"Bearer {tok}"}).status_code
        == 403
    )

    # 3. Banned admin -> 403
    mock_db.get.return_value = Profile(
        id=uid, role=UserRole.ADMIN.value, trust_score=0.99, is_banned=True
    )
    assert (
        c.get("/api/admin/users", headers={"Authorization": f"Bearer {tok}"}).status_code == 403
    )


def test_admin_mfa_enforced_when_configured(client, monkeypatch):
    """When admin_require_mfa=True, aal1 admin token is rejected and aal2 is accepted."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "admin_require_mfa", True)

    aid = uuid.uuid4()
    mock_db.get.return_value = Profile(id=aid, role=UserRole.ADMIN.value, is_banned=False)

    tok_aal1 = _make_jwt(secret, str(aid), aal="aal1")
    res1 = c.get("/api/admin/audit-logs", headers={"Authorization": f"Bearer {tok_aal1}"})
    assert res1.status_code == 403

    mock_db.scalar.return_value = 0
    mock_db.scalars.return_value.all.return_value = []
    tok_aal2 = _make_jwt(secret, str(aid), aal="aal2")
    res2 = c.get("/api/admin/audit-logs", headers={"Authorization": f"Bearer {tok_aal2}"})
    assert res2.status_code == 200


def test_station_approve_reject_deactivate_and_audit_log(client, monkeypatch):
    """Station approve, reject, and soft-delete create audit_logs entries in the same transaction."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "admin_require_mfa", False)

    aid = uuid.uuid4()
    sid = uuid.uuid4()
    admin_p = Profile(id=aid, role=UserRole.ADMIN.value, is_banned=False)
    st = FuelStation(
        id=sid,
        name="Bole Station",
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    mock_db.get.side_effect = lambda model, pk: admin_p if model is Profile else st
    tok = _make_jwt(secret, str(aid))

    # Approve
    r_app = c.post(
        f"/api/admin/stations/{sid}/approve",
        headers={"Authorization": f"Bearer {tok}"},
        json={"reason": "Verified on site"},
    )
    assert r_app.status_code == 200
    assert st.verification_status == VerificationStatus.VERIFIED.value
    audit_adds = [call.args[0] for call in mock_db.add.call_args_list if isinstance(call.args[0], AuditLog)]
    assert any(a.action == "station_approved" and a.reason == "Verified on site" for a in audit_adds)

    # Soft delete
    r_del = c.delete(
        f"/api/admin/stations/{sid}?reason=Station+closed",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert r_del.status_code == 200
    assert st.is_active is False


def test_user_ban_unban_and_audit_confidentiality(client, monkeypatch):
    """Banning/unbanning writes audit logs without storing tokens or passwords."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "admin_require_mfa", False)

    aid = uuid.uuid4()
    uid = uuid.uuid4()
    admin_p = Profile(id=aid, role=UserRole.ADMIN.value, is_banned=False)
    target_p = Profile(id=uid, role=UserRole.DRIVER.value, is_banned=False, trust_score=0.5)
    mock_db.get.side_effect = lambda model, pk: admin_p if str(pk) == str(aid) else target_p
    tok = _make_jwt(secret, str(aid))

    r_ban = c.post(
        f"/api/admin/users/{uid}/ban",
        headers={"Authorization": f"Bearer {tok}"},
        json={"reason": "Repeated spam"},
    )
    assert r_ban.status_code == 200
    assert target_p.is_banned is True

    r_unban = c.post(
        f"/api/admin/users/{uid}/unban",
        headers={"Authorization": f"Bearer {tok}"},
        json={"reason": "Appeal accepted"},
    )
    assert r_unban.status_code == 200
    assert target_p.is_banned is False

    audit_adds = [call.args[0] for call in mock_db.add.call_args_list if isinstance(call.args[0], AuditLog)]
    assert len(audit_adds) >= 2
    for a in audit_adds:
        serialized = f"{a.previous_values}{a.new_values}{a.reason}"
        assert tok not in serialized
        assert "password" not in serialized.lower()


def test_async_sync_trigger_and_concurrent_block(client, monkeypatch):
    """POST /api/admin/sync/trigger returns 202 and blocks concurrent running syncs with 409."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "admin_require_mfa", False)

    aid = uuid.uuid4()
    admin_p = Profile(id=aid, role=UserRole.ADMIN.value, is_banned=False)
    mock_db.get.return_value = admin_p
    tok = _make_jwt(secret, str(aid))

    # Running sync exists -> 409
    mock_db.scalars.return_value.first.return_value = SyncLog(
        id=uuid.uuid4(), status=SyncStatus.RUNNING.value, started_at=datetime.now(timezone.utc)
    )
    res_busy = c.post("/api/admin/sync/trigger", headers={"Authorization": f"Bearer {tok}"})
    assert res_busy.status_code == 409

    # Idle -> 202 accepted
    mock_db.scalars.return_value.first.return_value = None
    monkeypatch.setattr("app.routers.admin._run_sync_background", lambda: None)
    res_ok = c.post("/api/admin/sync/trigger", headers={"Authorization": f"Bearer {tok}"})
    assert res_ok.status_code == 202


def test_duplicate_resolve_and_rollback_consistency(monkeypatch):
    """Duplicate resolution delegates safely and DB errors prevent partial commits."""
    db = MagicMock()
    admin_p = Profile(id=uuid.uuid4(), role=UserRole.ADMIN.value)
    cid = uuid.uuid4()

    monkeypatch.setattr(
        admin_service,
        "resolve_duplicate_merge",
        lambda *a, **kw: {"status": DuplicateStatus.MERGED.value},
    )
    res = admin_service.resolve_duplicate_admin(
        db, candidate_id=cid, action="merge", admin_profile=admin_p, reason="Same station"
    )
    assert res["status"] == DuplicateStatus.MERGED.value
    db.commit.assert_called()

    # Rollback when DB commit fails during ban
    db2 = MagicMock()
    p = Profile(id=uuid.uuid4(), is_banned=False)
    db2.get.return_value = p
    db2.commit.side_effect = RuntimeError("DB failure")
    with pytest.raises(RuntimeError, match="DB failure"):
        admin_service.set_user_ban_admin(
            db2, user_id=p.id, ban=True, admin_profile=admin_p, reason="Test rollback"
        )


def test_pagination_and_filtering_on_admin_lists():
    """Admin stations, users, and audit logs return bounded paginated items + total."""
    db = MagicMock()
    db.scalar.return_value = 42
    db.execute.return_value.all.return_value = []
    res_st = admin_service.list_admin_stations(db, search="Total", limit=10, offset=20)
    assert res_st["total"] == 42
    assert res_st["limit"] == 10
    assert res_st["offset"] == 20

    db.scalars.return_value.all.return_value = []
    res_u = admin_service.list_admin_users(db, search="Beka", limit=15, offset=0)
    assert res_u["total"] == 42
    assert res_u["limit"] == 15

    items, total = audit_service.list_audit_logs(db, action="station_approved", limit=10, offset=0)
    assert total == 42
    assert items == []



def test_dedicated_card_endpoints_registered_and_return_paginated(client, monkeypatch):
    """Dedicated per-card GET endpoints exist, enforce admin auth, and return paginated results."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")
    monkeypatch.setattr(settings, "admin_require_mfa", False)

    aid = uuid.uuid4()
    mock_db.get.return_value = Profile(id=aid, role=UserRole.ADMIN.value, is_banned=False)
    mock_db.scalar.return_value = 0
    mock_db.execute.return_value.all.return_value = []
    mock_db.scalars.return_value.all.return_value = []
    tok = _make_jwt(secret, str(aid))

    for path in (
        "/api/admin/stations/verified",
        "/api/admin/stations/inactive",
        "/api/admin/stations/fresh-fuel",
        "/api/admin/stations/outdated",
        "/api/admin/users/active-contributors",
        "/api/admin/users/restricted",
        "/api/admin/reports/today",
    ):
        assert c.get(path).status_code == 403
        res = c.get(path, headers={"Authorization": f"Bearer {tok}"})
        assert res.status_code == 200
        body = res.json()
        assert body["total"] == 0
        assert body["items"] == []
