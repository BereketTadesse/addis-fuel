"""Regression tests for reputation hardening: Data API lockdown, confirmation farming,
deadlock-safe lock ordering, and the scheduled evaluation script."""
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models import (
    ConfirmationDecision,
    FuelReport,
    FuelStation,
    FuelType,
    Profile,
    ReportValidationStatus,
    StationConfirmation,
    StationFuel,
    TrustEventReason,
    UserRole,
    VerificationStatus,
)
from app.services import report_validation_service, reporting_service, reputation_service

BACKEND = Path(__file__).resolve().parents[1]


def _report(user_id, sf_id, minutes_ago, now, *, is_confirmation=False, **obs):
    return FuelReport(
        id=uuid.uuid4(),
        station_fuel_id=sf_id,
        user_id=user_id,
        is_valid=True,
        is_confirmation=is_confirmation,
        validation_status=ReportValidationStatus.PENDING.value,
        queue_validation_status=ReportValidationStatus.PENDING.value,
        created_at=now - timedelta(minutes=minutes_ago),
        **obs,
    )


def test_trust_events_table_is_locked_down_in_migration():
    """trust_score_events must not be reachable through the Supabase Data API (anon/authenticated)."""
    src = (BACKEND / "alembic/versions/20261202_0005_trust_score_and_reputation_system.py").read_text()
    assert "ALTER TABLE public.trust_score_events ENABLE ROW LEVEL SECURITY" in src
    assert "REVOKE ALL ON TABLE public.trust_score_events FROM anon" in src
    assert "REVOKE ALL ON TABLE public.trust_score_events FROM authenticated" in src
    assert '"is_confirmation"' in src


def test_confirmations_corroborate_others_but_are_never_rewarded(monkeypatch):
    """Tapping 'confirm' copies the shown status, so it can support an original report but earns nothing."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    sf_id = uuid.uuid4()
    original_user, confirmer_a, confirmer_b = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    original = _report(original_user, sf_id, 10, now, availability="available")
    conf_a = _report(confirmer_a, sf_id, 6, now, is_confirmation=True, availability="available")
    conf_b = _report(confirmer_b, sf_id, 4, now, is_confirmation=True, availability="available")
    db.scalars.return_value.all.return_value = [original, conf_a, conf_b]
    db.get.return_value = Profile(id=original_user, validated_reports=0)

    rewarded = []
    monkeypatch.setattr(
        report_validation_service,
        "apply_trust_adjustment",
        lambda db_, **kw: (rewarded.append(kw) or MagicMock(), True),
    )

    res = report_validation_service.evaluate_recent_reports_for_station_fuel(db, sf_id, now=now)

    assert res["fuel_corroborated"] == 1
    assert [kw["user_id"] for kw in rewarded] == [original_user]
    assert original.validation_status == ReportValidationStatus.CORROBORATED.value
    assert conf_a.validation_status == ReportValidationStatus.PENDING.value
    assert conf_b.validation_status == ReportValidationStatus.PENDING.value


def test_evaluation_locks_station_fuel_then_rewards_in_user_id_order(monkeypatch):
    """Profiles must be locked in ascending user_id order so concurrent evaluations cannot deadlock."""
    db = MagicMock()
    now = datetime.now(timezone.utc)
    sf_id = uuid.uuid4()
    users = [uuid.uuid4() for _ in range(4)]
    # Submit in reverse-sorted order so a naive loop would lock in descending order
    reports = [
        _report(u, sf_id, 12 - i * 2, now, availability="available")
        for i, u in enumerate(sorted(users, key=str, reverse=True))
    ]
    db.scalars.return_value.all.return_value = reports
    db.get.side_effect = lambda model, uid: Profile(id=uid, validated_reports=0)

    order = []
    monkeypatch.setattr(
        report_validation_service,
        "apply_trust_adjustment",
        lambda db_, **kw: (order.append(kw["user_id"]) or MagicMock(), True),
    )

    report_validation_service.evaluate_recent_reports_for_station_fuel(db, sf_id, now=now)

    assert db.execute.called  # station_fuel row lock taken before any profile lock
    assert order == sorted(users, key=str)


def test_station_verification_rewards_lock_profiles_in_user_id_order(monkeypatch):
    db = MagicMock()
    creator = uuid.uuid4()
    confirmers = [uuid.uuid4() for _ in range(3)]
    station = FuelStation(id=uuid.uuid4(), added_by=creator, verification_method="community")
    db.scalars.return_value.all.return_value = [
        StationConfirmation(id=uuid.uuid4(), station_id=station.id, user_id=u, decision=ConfirmationDecision.CONFIRM.value)
        for u in sorted(confirmers, key=str, reverse=True)
    ]
    db.get.side_effect = lambda model, uid: Profile(
        id=uid, is_banned=False, verified_stations_added=0, successful_confirmations=0
    )

    order = []
    monkeypatch.setattr(
        reputation_service,
        "apply_trust_adjustment",
        lambda db_, **kw: (order.append((kw["user_id"], kw["reason"])) or MagicMock(), True),
    )

    reputation_service.reward_verified_station(db, station)

    assert [u for u, _ in order] == sorted([creator, *confirmers], key=str)
    reasons = dict(order)
    assert reasons[creator] == TrustEventReason.STATION_VERIFIED.value
    assert all(reasons[c] == TrustEventReason.STATION_CONFIRMATION_VALIDATED.value for c in confirmers)


def _submission_mocks(now):
    db = MagicMock()
    profile = Profile(
        id=uuid.uuid4(), role=UserRole.DRIVER.value, trust_score=0.6, is_banned=False, total_reports=0
    )
    st = FuelStation(id=uuid.uuid4(), name="Total Bole", verification_status=VerificationStatus.VERIFIED.value, is_active=True)
    ft = FuelType(id=1, code="petrol", name="Benzine", is_active=True)
    sf = StationFuel(id=uuid.uuid4(), station_id=st.id, fuel_type_id=1, current_status="unknown", queue_status="unknown")
    db.execute.return_value.first.return_value = (st, 9.01, 38.76)
    db.scalars.return_value.first.side_effect = [ft, None]  # no idempotent replay
    db.scalars.return_value.one.return_value = sf  # station_fuel: upserted then locked
    return db, profile, st


def test_report_is_committed_before_evaluation_and_survives_evaluation_failure(monkeypatch):
    now = datetime.now(timezone.utc)
    db, profile, st = _submission_mocks(now)
    calls = []
    db.commit.side_effect = lambda: calls.append("commit")
    db.rollback.side_effect = lambda: calls.append("rollback")
    monkeypatch.setattr(reporting_service, "enforce_report_rate_limits", lambda *a, **k: None)
    monkeypatch.setattr(reporting_service, "recompute_station_fuel_state", lambda *a, **k: None)

    def failing_eval(*a, **k):
        calls.append("evaluate")
        raise RuntimeError("deadlock detected")

    monkeypatch.setattr(reporting_service, "evaluate_recent_reports_for_station_fuel", failing_eval)

    res = reporting_service.submit_fuel_report_service(
        db, station_id=st.id, profile=profile, fuel_code="petrol", availability="available",
        queue_status=None, queue_length=None, waiting_minutes=None, user_lat=9.01, user_lng=38.76, now=now,
    )

    assert calls == ["commit", "evaluate", "rollback"]
    assert res["idempotent_replay"] is False


def test_confirmation_report_is_flagged_and_settled_immediately(monkeypatch):
    now = datetime.now(timezone.utc)
    db, profile, st = _submission_mocks(now)
    monkeypatch.setattr(reporting_service, "enforce_report_rate_limits", lambda *a, **k: None)
    monkeypatch.setattr(reporting_service, "recompute_station_fuel_state", lambda *a, **k: None)
    monkeypatch.setattr(reporting_service, "evaluate_recent_reports_for_station_fuel", lambda *a, **k: {})

    reporting_service.submit_fuel_report_service(
        db, station_id=st.id, profile=profile, fuel_code="petrol", availability="available",
        queue_status=None, queue_length=None, waiting_minutes=None, user_lat=9.01, user_lng=38.76,
        is_confirmation=True, now=now,
    )

    added = [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], FuelReport)]
    assert len(added) == 1
    rep = added[0]
    assert rep.is_confirmation is True
    assert rep.validation_status == ReportValidationStatus.INCONCLUSIVE.value
    assert rep.queue_validation_status == ReportValidationStatus.INCONCLUSIVE.value


def test_evaluate_pending_reports_script_initializes_database(monkeypatch):
    sys.path.insert(0, str(BACKEND / "scripts"))
    import evaluate_pending_reports as script

    events = []
    monkeypatch.setattr(script, "init_db", lambda: events.append("init"))
    monkeypatch.setattr(script, "close_db", lambda: events.append("close"))

    class _Scope:
        def __enter__(self):
            events.append("session")
            return MagicMock()

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(script, "session_scope", lambda: _Scope())
    monkeypatch.setattr(script, "evaluate_pending_reports_batch", lambda db: {"ok": True})

    script.main()
    assert events == ["init", "session", "close"]
