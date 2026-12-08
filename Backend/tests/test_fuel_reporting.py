import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.db import get_db
from app.main import app
from app.models import (
    FuelAvailabilityStatus,
    FuelReport,
    FuelStation,
    FuelType,
    Profile,
    QueueStatus,
    StationFuel,
    UserRole,
    VerificationStatus,
)
from app.services import protection, reporting_service


@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as c:
        yield c, mock_db
    app.dependency_overrides.clear()


def _make_jwt(secret: str, sub: str, is_anonymous: bool = False) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "aud": "authenticated",
            "iss": "https://demo-project.supabase.co/auth/v1",
            "is_anonymous": is_anonymous,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )


def test_unauthorized_anonymous_and_banned_user_rejected(client, monkeypatch):
    """Unauthorized, anonymous, and banned users cannot submit fuel reports."""
    c, mock_db = client
    sid = str(uuid.uuid4())
    payload = {
        "fuel_code": "petrol",
        "availability": "available",
        "user_lat": 9.01,
        "user_lng": 38.76,
    }

    # 1. Unauthorized guest -> 401
    assert c.post(f"/api/stations/{sid}/reports", json=payload).status_code == 401

    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    # 2. Anonymous token -> 403
    anon_tok = _make_jwt(secret, str(uuid.uuid4()), is_anonymous=True)
    res_anon = c.post(
        f"/api/stations/{sid}/reports",
        headers={"Authorization": f"Bearer {anon_tok}"},
        json=payload,
    )
    assert res_anon.status_code == 403

    # 3. Banned user -> 403
    uid = uuid.uuid4()
    mock_db.get.return_value = Profile(
        id=uid, role=UserRole.DRIVER.value, trust_score=0.5, is_banned=True
    )
    tok = _make_jwt(secret, str(uid))
    res_ban = c.post(
        f"/api/stations/{sid}/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json=payload,
    )
    assert res_ban.status_code == 403


def test_invalid_station_fuel_type_and_queue_observations(client, monkeypatch):
    """Invalid station UUIDs, unknown fuel_code, invalid queue values, and empty observations fail cleanly."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    uid = uuid.uuid4()
    mock_db.get.return_value = Profile(
        id=uid, role=UserRole.DRIVER.value, trust_score=0.5, is_banned=False
    )
    tok = _make_jwt(secret, str(uid))

    # Invalid station UUID -> 422 (path parameter is typed as uuid.UUID)
    r_bad_id = c.post(
        "/api/stations/not-a-uuid/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json={"fuel_code": "petrol", "availability": "available", "user_lat": 9.0, "user_lng": 38.76},
    )
    assert r_bad_id.status_code == 422

    # Invalid queue status -> 422
    r_bad_q = c.post(
        f"/api/stations/{uuid.uuid4()}/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json={"fuel_code": "petrol", "queue_status": "huge", "user_lat": 9.0, "user_lng": 38.76},
    )
    assert r_bad_q.status_code == 422

    # Negative queue_length -> 422
    r_neg_q = c.post(
        f"/api/stations/{uuid.uuid4()}/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json={"fuel_code": "petrol", "queue_length": -3, "user_lat": 9.0, "user_lng": 38.76},
    )
    assert r_neg_q.status_code == 422

    # Unknown-only observation treated as missing -> 422
    r_unknown_only = c.post(
        f"/api/stations/{uuid.uuid4()}/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json={"fuel_code": "petrol", "availability": "unknown", "user_lat": 9.0, "user_lng": 38.76},
    )
    assert r_unknown_only.status_code == 422

    # Unknown fuel_code -> 400
    st = FuelStation(
        id=uuid.uuid4(),
        name="Test Station",
        verification_status=VerificationStatus.VERIFIED.value,
        is_active=True,
    )
    mock_db.execute.return_value.first.return_value = (st, 9.01, 38.76)
    mock_db.scalars.return_value.first.return_value = None
    r_bad_fuel = c.post(
        f"/api/stations/{st.id}/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json={"fuel_code": "kerosene", "availability": "available", "user_lat": 9.01, "user_lng": 38.76},
    )
    assert r_bad_fuel.status_code == 400


def test_gps_proximity_300m_and_accuracy_validation(monkeypatch):
    """Reports >300m away return 403 and low GPS accuracy returns 422."""
    monkeypatch.setattr(settings, "report_max_distance_meters", 300.0)
    db = MagicMock()
    profile = Profile(id=uuid.uuid4(), role=UserRole.DRIVER.value, trust_score=0.5, is_banned=False)
    st = FuelStation(
        id=uuid.uuid4(),
        name="Bole Station",
        verification_status=VerificationStatus.VERIFIED.value,
        is_active=True,
    )
    db.execute.return_value.first.return_value = (st, 9.0108, 38.7613)

    # 1. GPS accuracy >50m -> 422
    with pytest.raises(HTTPException) as exc_acc:
        reporting_service.submit_fuel_report_service(
            db,
            station_id=st.id,
            profile=profile,
            fuel_code="petrol",
            availability="available",
            queue_status=None,
            queue_length=None,
            waiting_minutes=None,
            user_lat=9.0108,
            user_lng=38.7613,
            gps_accuracy_meters=85.0,
        )
    assert exc_acc.value.status_code == 422

    # 2. Distance >300m (~550m away) -> 403
    with pytest.raises(HTTPException) as exc_dist:
        reporting_service.submit_fuel_report_service(
            db,
            station_id=st.id,
            profile=profile,
            fuel_code="petrol",
            availability="available",
            queue_status=None,
            queue_length=None,
            waiting_minutes=None,
            user_lat=9.0158,
            user_lng=38.7613,
            gps_accuracy_meters=10.0,
        )
    assert exc_dist.value.status_code == 403


def test_cooldown_daily_limits_and_profile_locking():
    """Rate limiter locks profile row (with_for_update) and enforces daily cap, 60s cooldown, and 15m same-fuel cooldown."""
    db = MagicMock()
    uid = uuid.uuid4()
    sf_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    # 1. Daily limit (10/day) -> 429
    db.scalar.return_value = 10
    with pytest.raises(HTTPException) as exc_day:
        protection.enforce_report_rate_limits(db, uid, sf_id, now=now)
    assert exc_day.value.status_code == 429
    # Verify Profile row lock was requested for concurrency safety
    assert db.scalars.return_value.one.called

    # 2. Global 60s cooldown -> 429
    db.scalar.side_effect = [1, now - timedelta(seconds=20)]
    with pytest.raises(HTTPException) as exc_cool:
        protection.enforce_report_rate_limits(db, uid, sf_id, now=now)
    assert exc_cool.value.status_code == 429

    # 3. Same-station-fuel 15m cooldown -> 429
    db.scalar.side_effect = [1, now - timedelta(minutes=5), uuid.uuid4()]
    with pytest.raises(HTTPException) as exc_same:
        protection.enforce_report_rate_limits(db, uid, sf_id, now=now)
    assert exc_same.value.status_code == 429


def test_duplicate_request_idempotent_replay():
    """Identical retried report within retry window returns idempotent_replay=True without inserting a duplicate."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    profile = Profile(id=uuid.uuid4(), role=UserRole.DRIVER.value, trust_score=0.6, is_banned=False)
    st = FuelStation(
        id=uuid.uuid4(),
        name="Total Bole",
        verification_status=VerificationStatus.VERIFIED.value,
        is_active=True,
    )
    ft = FuelType(id=1, code="petrol", name="Benzine", is_active=True)
    sf = StationFuel(
        id=uuid.uuid4(),
        station_id=st.id,
        fuel_type_id=1,
        current_status="available",
        queue_status="none",
        confidence_score=1.0,
        has_conflicting_reports=False,
    )
    existing_rep = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf.id,
        user_id=profile.id,
        availability="available",
        queue_status="none",
        created_at=now - timedelta(seconds=10),
    )

    db.execute.return_value.first.return_value = (st, 9.01, 38.76)
    db.scalars.return_value.first.side_effect = [ft, existing_rep]
    db.scalars.return_value.one.return_value = sf  # station_fuel: upserted then locked

    res = reporting_service.submit_fuel_report_service(
        db,
        station_id=st.id,
        profile=profile,
        fuel_code="petrol",
        availability="available",
        queue_status="none",
        queue_length=None,
        waiting_minutes=None,
        user_lat=9.01,
        user_lng=38.76,
        now=now,
    )
    assert res["idempotent_replay"] is True
    assert res["report_id"] == str(existing_rep.id)
    db.add.assert_not_called()


def test_weighted_aggregation_conflicts_ties_and_single_vote_per_user():
    """Tests freshness*trust weights, latest-only per user, >60% agreement, conflict flag, and exact tie -> unknown."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    sf = StationFuel(id=uuid.uuid4(), station_id=uuid.uuid4(), fuel_type_id=1)

    u1, u2, u3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    # u1 submits twice (newer 'available' at 10m ago overrides older 'unavailable' at 20m ago)
    # u2 submits 'unavailable' at 45m ago (freshness=0.6, trust=0.5 -> 0.30)
    # u3 submits 'available' at 100m ago (freshness=0.3, trust=0.8 -> 0.24)
    # u1 latest: freshness=1.0 * trust=0.8 = 0.80 -> total available = 1.04, unavailable = 0.30 -> 1.04/1.34 = 0.776 (>60%, no conflict)
    reports = [
        FuelReport(id=uuid.uuid4(), station_fuel_id=sf.id, user_id=u1, availability="available", created_at=now - timedelta(minutes=10)),
        FuelReport(id=uuid.uuid4(), station_fuel_id=sf.id, user_id=u1, availability="unavailable", created_at=now - timedelta(minutes=20)),
        FuelReport(id=uuid.uuid4(), station_fuel_id=sf.id, user_id=u2, availability="unavailable", created_at=now - timedelta(minutes=45)),
        FuelReport(id=uuid.uuid4(), station_fuel_id=sf.id, user_id=u3, availability="available", created_at=now - timedelta(minutes=100)),
    ]
    db.scalars.return_value.all.return_value = reports
    db.execute.return_value.all.return_value = [(u1, 0.8, False), (u2, 0.5, False), (u3, 0.8, False)]

    protection.recompute_station_fuel_state(db, sf, now=now)
    assert sf.current_status == "available"
    assert sf.has_conflicting_reports is False
    assert sf.confidence_score == round(1.04 / 1.34, 3)

    # Exact tie -> unknown + conflict=True
    reports_tie = [
        FuelReport(id=uuid.uuid4(), station_fuel_id=sf.id, user_id=u1, availability="available", created_at=now - timedelta(minutes=5)),
        FuelReport(id=uuid.uuid4(), station_fuel_id=sf.id, user_id=u2, availability="unavailable", created_at=now - timedelta(minutes=5)),
    ]
    db.scalars.return_value.all.return_value = reports_tie
    db.execute.return_value.all.return_value = [(u1, 0.5, False), (u2, 0.5, False)]

    protection.recompute_station_fuel_state(db, sf, now=now)
    assert sf.current_status == FuelAvailabilityStatus.UNKNOWN.value
    assert sf.has_conflicting_reports is True
    assert sf.confidence_score == 0.5


def test_independent_queue_weighted_median_and_expiration():
    """Queue aggregation computes weighted median excluding missing values, and >4h expiration returns unknown."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    sf = StationFuel(id=uuid.uuid4(), station_id=uuid.uuid4(), fuel_type_id=1)
    u1, u2, u3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    # Availability only from u1; queue from u1, u2, u3 (u2 missing waiting_minutes -> excluded, not 0)
    reports = [
        FuelReport(
            id=uuid.uuid4(),
            station_fuel_id=sf.id,
            user_id=u1,
            availability="available",
            queue_status="long",
            queue_length=30,
            waiting_minutes=45,
            created_at=now - timedelta(minutes=5),
        ),
        FuelReport(
            id=uuid.uuid4(),
            station_fuel_id=sf.id,
            user_id=u2,
            queue_status="medium",
            queue_length=12,
            waiting_minutes=None,
            created_at=now - timedelta(minutes=10),
        ),
        FuelReport(
            id=uuid.uuid4(),
            station_fuel_id=sf.id,
            user_id=u3,
            queue_status="long",
            queue_length=18,
            waiting_minutes=20,
            created_at=now - timedelta(minutes=15),
        ),
    ]
    db.scalars.return_value.all.return_value = reports
    db.execute.return_value.all.return_value = [(u1, 0.5, False), (u2, 0.5, False), (u3, 0.5, False)]

    protection.recompute_station_fuel_state(db, sf, now=now)
    assert sf.current_status == "available"
    assert sf.queue_status == "long"
    assert sf.queue_length == 18  # weighted median of [12, 18, 30]
    assert sf.waiting_minutes == 20  # weighted median of [20, 45] (u2 excluded, not 0)

    # Expiration check after >4 hours on serialize_station_fuel
    sf.last_reported_at = now - timedelta(hours=5)
    sf.queue_updated_at = now - timedelta(hours=5)
    view = reporting_service.serialize_station_fuel(sf, now=now)
    assert view["availability"] == FuelAvailabilityStatus.UNKNOWN.value
    assert view["queue_status"] == QueueStatus.UNKNOWN.value
    assert view["queue_length"] is None
    assert view["waiting_minutes"] is None


def test_admin_invalidation_and_historical_cleanup(client, monkeypatch):
    """Admin POST /api/admin/reports/{id}/invalidate recalculates state, and cleanup deletes >30d reports."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    admin_id = uuid.uuid4()
    admin_profile = Profile(id=admin_id, role=UserRole.ADMIN.value, is_banned=False)
    sf = StationFuel(id=uuid.uuid4(), station_id=uuid.uuid4(), fuel_type_id=1)
    rep_id = uuid.uuid4()
    author = Profile(id=uuid.uuid4(), invalidated_reports=0)
    rep = FuelReport(id=rep_id, station_fuel_id=sf.id, user_id=author.id, availability="available", is_valid=True)
    rep.station_fuel = sf

    mock_db.get.side_effect = (
        lambda model, pk: admin_profile if pk == admin_id else author if model is Profile else rep
    )
    mock_db.scalars.return_value.all.return_value = []  # No remaining valid reports

    tok = _make_jwt(secret, str(admin_id))
    # A reason is required
    assert c.post(
        f"/api/admin/reports/{rep_id}/invalidate",
        headers={"Authorization": f"Bearer {tok}"},
    ).status_code == 422
    res = c.post(
        f"/api/admin/reports/{rep_id}/invalidate",
        headers={"Authorization": f"Bearer {tok}"},
        params={"reason_note": "Confirmed false report"},
    )
    assert res.status_code == 200
    assert rep.is_valid is False
    assert sf.current_status == FuelAvailabilityStatus.UNKNOWN.value

    # Cleanup deletes >30d old reports
    mock_db.execute.return_value.rowcount = 42
    deleted = protection.cleanup_old_fuel_reports(mock_db, retention_days=30)
    assert deleted == 42

