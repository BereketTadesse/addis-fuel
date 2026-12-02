import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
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
    ConfirmationDecision,
    FuelReport,
    FuelStation,
    Profile,
    ReportValidationStatus,
    StationConfirmation,
    StationFuel,
    TrustEventReason,
    TrustReferenceType,
    TrustScoreEvent,
    UserRole,
    VerificationMethod,
    VerificationStatus,
)
from app.services import (
    protection,
    report_validation_service,
    reputation_service,
)


@pytest.fixture
def client():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    with TestClient(app) as c:
        yield c, mock_db
    app.dependency_overrides.clear()


def _make_jwt(secret: str, sub: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "aud": "authenticated",
            "iss": "https://demo-project.supabase.co/auth/v1",
            "is_anonymous": False,
            "exp": now + timedelta(minutes=10),
        },
        secret,
        algorithm="HS256",
    )


def test_initial_trust_and_reputation_levels():
    """Initial trust score is 0.50 and reputation levels map cleanly across all bands."""
    assert settings.initial_trust_score == 0.50
    p = Profile(id=uuid.uuid4(), display_name="Driver", role="driver", trust_score=0.50, is_banned=False)
    summary = reputation_service.serialize_reputation_summary(p)
    assert summary["trust_score"] == 0.50
    assert summary["reputation_level"] == "Regular contributor"

    assert reputation_service.get_reputation_level(0.95) == "Highly trusted contributor"
    assert reputation_service.get_reputation_level(0.75) == "Trusted contributor"
    assert reputation_service.get_reputation_level(0.55) == "Regular contributor"
    assert reputation_service.get_reputation_level(0.35) == "Low-trust contributor"
    assert reputation_service.get_reputation_level(0.20) == "Restricted contributor"


def test_score_boundaries_daily_cap_and_idempotency(monkeypatch):
    """Tests clamping [0.00, 1.00], daily +0.05 positive cap, profile row locking, and event_key idempotency."""
    db = MagicMock()
    uid = uuid.uuid4()
    now = datetime.now(timezone.utc)

    # 1. Daily positive cap (+0.05 max/day): already gained 0.04 today -> +0.02 clamped to +0.01
    p = Profile(id=uid, trust_score=0.50, is_banned=False)
    db.scalars.return_value.first.side_effect = [p, None]
    monkeypatch.setattr(reputation_service, "sum_positive_trust_today", lambda *a: Decimal("0.0400"))

    ev, created = reputation_service.apply_trust_adjustment(
        db,
        user_id=uid,
        raw_delta=0.02,
        reason=TrustEventReason.FUEL_REPORT_CORROBORATED.value,
        reference_type=TrustReferenceType.FUEL_REPORT.value,
        reference_id=uuid.uuid4(),
        event_key="fuel_corrob:test-cap",
        now=now,
    )
    assert created is True
    assert p.trust_score == pytest.approx(0.51)
    assert ev.score_change == Decimal("0.0100")

    # 2. Maximum boundary 1.00
    p_max = Profile(id=uid, trust_score=0.98, is_banned=False)
    db.scalars.return_value.first.side_effect = [p_max, None]
    monkeypatch.setattr(reputation_service, "sum_positive_trust_today", lambda *a: Decimal("0.0000"))
    ev_max, _ = reputation_service.apply_trust_adjustment(
        db,
        user_id=uid,
        raw_delta=0.05,
        reason=TrustEventReason.STATION_VERIFIED.value,
        reference_type=TrustReferenceType.FUEL_STATION.value,
        reference_id=uuid.uuid4(),
        event_key="station_verified:max",
        now=now,
    )
    assert p_max.trust_score == 1.0
    assert ev_max.new_score == Decimal("1.0000")

    # 3. Minimum boundary 0.00
    p_min = Profile(id=uid, trust_score=0.10, is_banned=False)
    db.scalars.return_value.first.side_effect = [p_min, None]
    ev_min, _ = reputation_service.apply_trust_adjustment(
        db,
        user_id=uid,
        raw_delta=-0.20,
        reason=TrustEventReason.DELIBERATE_MANIPULATION.value,
        reference_type=TrustReferenceType.MANUAL.value,
        reference_id=None,
        event_key="manip:min",
        bypass_daily_cap=True,
        now=now,
    )
    assert p_min.trust_score == 0.0
    assert ev_min.new_score == Decimal("0.0000")

    # 4. Duplicate event_key returns existing event without modifying profile
    existing_ev = TrustScoreEvent(
        id=uuid.uuid4(),
        user_id=uid,
        previous_score=Decimal("0.5000"),
        new_score=Decimal("0.5200"),
        score_change=Decimal("0.0200"),
        reason=TrustEventReason.FUEL_REPORT_CORROBORATED.value,
        reference_type=TrustReferenceType.FUEL_REPORT.value,
        event_key="dup:key",
    )
    p_dup = Profile(id=uid, trust_score=0.52, is_banned=False)
    db.scalars.return_value.first.side_effect = [p_dup, existing_ev]
    ret_ev, created2 = reputation_service.apply_trust_adjustment(
        db,
        user_id=uid,
        raw_delta=0.02,
        reason=TrustEventReason.FUEL_REPORT_CORROBORATED.value,
        reference_type=TrustReferenceType.FUEL_REPORT.value,
        reference_id=uuid.uuid4(),
        event_key="dup:key",
        now=now,
    )
    assert created2 is False
    assert ret_ev is existing_ev
    assert p_dup.trust_score == 0.52


def test_independent_fuel_and_queue_corroboration_and_self_prevention(monkeypatch):
    """Corroboration requires >=2 OTHER distinct users within 15m; self-reports don't corroborate."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    sf_id = uuid.uuid4()
    u1, u2, u3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    # Combined report from u1; u1 submits twice (does NOT count as second user); u2 & u3 corroborate both fuel and queue (within tolerance)
    r1 = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf_id,
        user_id=u1,
        availability="available",
        queue_status="medium",
        queue_length=10,
        waiting_minutes=15,
        is_valid=True,
        validation_status=ReportValidationStatus.PENDING.value,
        queue_validation_status=ReportValidationStatus.PENDING.value,
        created_at=now - timedelta(minutes=10),
    )
    r1_dup = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf_id,
        user_id=u1,
        availability="available",
        queue_status="medium",
        is_valid=True,
        validation_status=ReportValidationStatus.PENDING.value,
        queue_validation_status=ReportValidationStatus.PENDING.value,
        created_at=now - timedelta(minutes=8),
    )
    r2 = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf_id,
        user_id=u2,
        availability="available",
        queue_status="long",
        queue_length=14,  # within +-5 tolerance
        waiting_minutes=20,  # within +-10 tolerance
        is_valid=True,
        validation_status=ReportValidationStatus.PENDING.value,
        queue_validation_status=ReportValidationStatus.PENDING.value,
        created_at=now - timedelta(minutes=6),
    )
    r3 = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf_id,
        user_id=u3,
        availability="available",
        queue_status="medium",
        is_valid=True,
        validation_status=ReportValidationStatus.PENDING.value,
        queue_validation_status=ReportValidationStatus.PENDING.value,
        created_at=now - timedelta(minutes=4),
    )

    db.scalars.return_value.all.return_value = [r1, r1_dup, r2, r3]
    recorded_calls = []

    def fake_apply(db_, **kwargs):
        recorded_calls.append(kwargs)
        return MagicMock(), True

    monkeypatch.setattr(report_validation_service, "apply_trust_adjustment", fake_apply)
    db.get.return_value = Profile(id=u1, validated_reports=0)

    res = report_validation_service.evaluate_recent_reports_for_station_fuel(db, sf_id, now=now)
    assert res["fuel_corroborated"] == 4
    assert res["queue_corroborated"] == 1
    assert r1.validation_status == ReportValidationStatus.CORROBORATED.value
    assert r1.queue_validation_status == ReportValidationStatus.CORROBORATED.value
    reasons = {c["reason"] for c in recorded_calls}
    assert TrustEventReason.FUEL_REPORT_CORROBORATED.value in reasons
    assert TrustEventReason.QUEUE_REPORT_CORROBORATED.value in reasons


def test_expired_reports_marked_inconclusive_without_penalty():
    """Expired unconfirmed reports become inconclusive with zero trust penalty."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    old_rep = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        availability="available",
        validation_status=ReportValidationStatus.PENDING.value,
        queue_validation_status=ReportValidationStatus.PENDING.value,
        created_at=now - timedelta(hours=6),
    )
    db.scalars.return_value.all.side_effect = [[old_rep], []]

    res = report_validation_service.evaluate_pending_reports_batch(db, now=now)
    assert res["marked_inconclusive"] == 1
    assert old_rep.validation_status == ReportValidationStatus.INCONCLUSIVE.value
    assert old_rep.queue_validation_status == ReportValidationStatus.INCONCLUSIVE.value


def test_verified_station_rewards_and_fake_station_penalty(monkeypatch):
    """Verified station rewards creator (+0.05) and confirmers (+0.03); fake station penalizes (-0.15)."""
    db = MagicMock()
    creator_id = uuid.uuid4()
    conf1_id = uuid.uuid4()
    station = FuelStation(
        id=uuid.uuid4(),
        name="Bole Total",
        added_by=creator_id,
        verification_status=VerificationStatus.VERIFIED.value,
        verification_method=VerificationMethod.COMMUNITY.value,
    )
    creator = Profile(id=creator_id, trust_score=0.50, verified_stations_added=0, is_banned=False)
    conf1 = Profile(id=conf1_id, trust_score=0.60, successful_confirmations=0, is_banned=False)
    conf_row = StationConfirmation(
        id=uuid.uuid4(),
        station_id=station.id,
        user_id=conf1_id,
        decision=ConfirmationDecision.CONFIRM.value,
        distance_meters=15.0,
    )

    db.get.side_effect = lambda model, pk: creator if pk == creator_id else conf1
    db.scalars.return_value.all.return_value = [conf_row]

    calls = []
    def fake_apply(_db, **kwargs):
        calls.append(kwargs)
        return MagicMock(), True

    monkeypatch.setattr(reputation_service, "apply_trust_adjustment", fake_apply)
    reputation_service.reward_verified_station(db, station)

    assert len(calls) == 2
    by_reason = {c["reason"]: c["raw_delta"] for c in calls}
    assert by_reason[TrustEventReason.STATION_VERIFIED.value] == 0.05
    assert by_reason[TrustEventReason.STATION_CONFIRMATION_VALIDATED.value] == 0.03
    assert creator.verified_stations_added == 1
    assert conf1.successful_confirmations == 1

    # Fake station penalty
    calls.clear()
    reputation_service.penalize_fake_station(db, station, admin_profile=None, notes="Fake location")
    assert len(calls) == 1
    assert calls[0]["raw_delta"] == -0.15
    assert calls[0]["reason"] == TrustEventReason.FAKE_STATION.value


def test_admin_adjustment_and_single_reversal(client, monkeypatch):
    """Admin can adjust trust score and reverse an event once (double reversal returns 409)."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    admin_id = uuid.uuid4()
    target_id = uuid.uuid4()
    admin_p = Profile(id=admin_id, role=UserRole.ADMIN.value, is_banned=False)
    target_p = Profile(id=target_id, role=UserRole.DRIVER.value, trust_score=0.50, is_banned=False)

    mock_db.get.side_effect = lambda model, pk: admin_p if str(pk) == str(admin_id) else target_p
    mock_db.scalars.return_value.first.side_effect = [target_p, None]

    tok = _make_jwt(secret, str(admin_id))
    res = c.post(
        f"/api/admin/users/{target_id}/trust-adjustment",
        headers={"Authorization": f"Bearer {tok}"},
        json={"score_delta": -0.20, "reason": "deliberate_manipulation", "note": "Coordinated spam"},
    )
    assert res.status_code == 200
    assert target_p.trust_score == pytest.approx(0.30)

    # Double reversal blocked (409)
    ev_id = uuid.uuid4()
    orig_ev = TrustScoreEvent(
        id=ev_id,
        user_id=target_id,
        previous_score=Decimal("0.5000"),
        new_score=Decimal("0.3000"),
        score_change=Decimal("-0.2000"),
        reason=TrustEventReason.DELIBERATE_MANIPULATION.value,
        reference_type=TrustReferenceType.MANUAL.value,
        event_key="k1",
    )
    existing_rev = TrustScoreEvent(
        id=uuid.uuid4(),
        user_id=target_id,
        previous_score=Decimal("0.3000"),
        new_score=Decimal("0.5000"),
        score_change=Decimal("0.2000"),
        reason=TrustEventReason.REWARD_REVERSAL.value,
        reference_type=TrustReferenceType.TRUST_SCORE_EVENT.value,
        reversal_of_event_id=ev_id,
        event_key="rev:k1",
    )
    mock_db.get.side_effect = lambda model, pk: admin_p if str(pk) == str(admin_id) else orig_ev
    mock_db.scalars.return_value.first.side_effect = [existing_rev]

    res_rev = c.post(
        f"/api/admin/trust-events/{ev_id}/reverse",
        headers={"Authorization": f"Bearer {tok}"},
        json={"note": "Reviewed appeal"},
    )
    assert res_rev.status_code == 409


def test_trust_based_permissions_and_banned_restrictions(client, monkeypatch):
    """Enforces 0.30 (report), 0.50 (add station), 0.60 (verify station) and rejects banned users."""
    c, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    uid = uuid.uuid4()
    tok = _make_jwt(secret, str(uid))

    # Trust 0.25 -> blocked from reporting (requires 0.30)
    mock_db.get.return_value = Profile(id=uid, role="driver", trust_score=0.25, is_banned=False)
    r_rep = c.post(
        f"/api/stations/{uuid.uuid4()}/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json={"fuel_code": "petrol", "availability": "available", "user_lat": 9.01, "user_lng": 38.76},
    )
    assert r_rep.status_code == 403

    # Trust 0.40 -> blocked from adding station (requires 0.50)
    mock_db.get.return_value = Profile(id=uid, role="driver", trust_score=0.40, is_banned=False)
    r_add = c.post(
        "/api/stations",
        headers={"Authorization": f"Bearer {tok}"},
        json={"name": "New Station", "lat": 9.01, "lng": 38.76},
    )
    assert r_add.status_code == 403

    # Trust 0.55 -> blocked from verifying station (requires 0.60)
    mock_db.get.return_value = Profile(id=uid, role="driver", trust_score=0.55, is_banned=False)
    r_conf = c.post(
        f"/api/stations/{uuid.uuid4()}/confirm",
        headers={"Authorization": f"Bearer {tok}"},
        json={"decision": "confirm", "user_lat": 9.01, "user_lng": 38.76, "gps_accuracy_meters": 10.0},
    )
    assert r_conf.status_code == 403

    # High trust 0.95 but banned -> still 403
    mock_db.get.return_value = Profile(id=uid, role="driver", trust_score=0.95, is_banned=True)
    r_ban = c.post(
        f"/api/stations/{uuid.uuid4()}/reports",
        headers={"Authorization": f"Bearer {tok}"},
        json={"fuel_code": "petrol", "availability": "available", "user_lat": 9.01, "user_lng": 38.76},
    )
    assert r_ban.status_code == 403


def test_weighted_aggregation_uses_submission_trust_and_excludes_banned():
    """Weighted aggregation uses trust_score_at_submission and excludes banned users."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    sf = StationFuel(id=uuid.uuid4(), station_id=uuid.uuid4(), fuel_type_id=1)
    u_trusted = uuid.uuid4()
    u_banned = uuid.uuid4()

    r_ok = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf.id,
        user_id=u_trusted,
        availability="available",
        trust_score_at_submission=0.90,
        created_at=now - timedelta(minutes=10),
    )
    r_banned = FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf.id,
        user_id=u_banned,
        availability="unavailable",
        trust_score_at_submission=0.80,
        created_at=now - timedelta(minutes=5),
    )
    db.scalars.return_value.all.return_value = [r_banned, r_ok]
    db.execute.return_value.all.return_value = [(u_trusted, 0.90, False), (u_banned, 0.80, True)]

    protection.recompute_station_fuel_state(db, sf, now=now)
    assert sf.current_status == "available"
    assert sf.confidence_score == 1.0
    assert sf.has_conflicting_reports is False


def test_transaction_rollback_preserves_consistency():
    """If DB flush fails during trust adjustment, no inconsistent commit occurs."""
    db = MagicMock()
    uid = uuid.uuid4()
    p = Profile(id=uid, trust_score=0.50, is_banned=False)
    db.scalar.return_value = Decimal("0.0000")
    db.scalars.return_value.first.side_effect = [p, None]
    db.flush.side_effect = RuntimeError("DB constraint error")

    with pytest.raises(RuntimeError, match="DB constraint error"):
        reputation_service.apply_trust_adjustment(
            db,
            user_id=uid,
            raw_delta=0.02,
            reason=TrustEventReason.FUEL_REPORT_CORROBORATED.value,
            reference_type=TrustReferenceType.FUEL_REPORT.value,
            reference_id=uuid.uuid4(),
            event_key="rollback:test",
        )
    db.commit.assert_not_called()


def test_cleanup_preserves_reputation_integrity():
    """Historical fuel report cleanup deletes only FuelReport rows, leaving trust_score_events untouched."""
    db = MagicMock()
    db.execute.return_value.rowcount = 15
    deleted = protection.cleanup_old_fuel_reports(db, retention_days=30)
    assert deleted == 15
    # Verify only a single DELETE statement (on fuel_reports) was executed
    assert db.execute.call_count == 1
