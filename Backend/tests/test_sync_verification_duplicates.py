import asyncio
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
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
    DuplicateCandidate,
    DuplicateStatus,
    FuelReport,
    FuelStation,
    FuelType,
    Profile,
    StationConfirmation,
    StationFuel,
    StationOsmLink,
    SyncLog,
    SyncStatus,
    UserRole,
    VerificationMethod,
    VerificationStatus,
)
from app.services import duplicate_service, osm_import, verification_service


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


# ---------------------------------------------------------------------------
# Part 1 / 6: OSM Synchronization Tests (Scenarios 1-5)
# ---------------------------------------------------------------------------


def test_sync_repeated_without_duplicates_and_discovers_new_station(monkeypatch):
    """Scenarios 1 & 2: Repeated sync updates existing link without duplicates and inserts new OSM stations."""
    db = MagicMock()
    fuel_types = [FuelType(id=1, code="petrol", name="Benzine"), FuelType(id=2, code="diesel", name="Nafta")]
    existing_station_id = uuid.uuid4()
    existing_station = FuelStation(
        id=existing_station_id,
        name="Total Bole",
        brand="Total",
        verification_status=VerificationStatus.VERIFIED.value,
        is_active=True,
    )
    existing_link = StationOsmLink(
        station_id=existing_station_id,
        osm_id=101,
        osm_type="node",
        osm_version=1,
        osm_tags={},
    )

    # First element matches existing_link; second element has no existing link and no nearby duplicate.
    db.scalars.return_value.all.return_value = fuel_types
    db.scalars.return_value.first.side_effect = [existing_link, None]
    db.get.return_value = existing_station
    monkeypatch.setattr(osm_import, "find_nearby_duplicate_stations", lambda *args, **kwargs: [])

    elements = [
        {"type": "node", "id": 101, "lat": 8.9972, "lon": 38.7868, "tags": {"name": "Total Bole"}},
        {
            "type": "node",
            "id": 202,
            "lat": 9.0310,
            "lon": 38.7520,
            "tags": {"name": "NOC Piassa", "fuel:diesel": "yes"},
        },
    ]
    log = SyncLog(id=uuid.uuid4(), trigger_type="scheduled", status="running")

    summary = osm_import.process_osm_elements(db, elements, log)

    assert summary == {"fetched": 2, "inserted": 1, "updated": 1, "skipped": 0, "duplicates": 0}
    assert log.status == SyncStatus.SUCCESS.value
    # New station + link + 1 StationFuel (diesel) were added, existing station preserved
    added_stations = [call.args[0] for call in db.add.call_args_list if isinstance(call.args[0], FuelStation)]
    assert len(added_stations) == 1
    assert added_stations[0].name == "NOC Piassa"
    assert added_stations[0].verification_method == VerificationMethod.OSM_IMPORT.value


def test_sync_reliable_osm_match_verifies_pending_community_station(monkeypatch):
    """Scenario 3: Existing pending community station matched closely (<=25m & >=0.85 name sim) becomes osm_match verified."""
    db = MagicMock()
    db.scalars.return_value.all.return_value = []
    db.scalars.return_value.first.return_value = None  # No existing OSM link

    pending_station = FuelStation(
        id=uuid.uuid4(),
        name="Total Bole",
        brand="Total",
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    monkeypatch.setattr(
        osm_import,
        "find_nearby_duplicate_stations",
        lambda *args, **kwargs: [(pending_station, 12.0)],
    )

    elements = [
        {"type": "node", "id": 303, "lat": 8.9972, "lon": 38.7868, "tags": {"name": "Total Bole", "brand": "Total"}}
    ]
    log = SyncLog(id=uuid.uuid4(), trigger_type="scheduled", status="running")

    summary = osm_import.process_osm_elements(db, elements, log)

    assert summary["updated"] == 1
    assert summary["inserted"] == 0
    assert pending_station.verification_status == VerificationStatus.VERIFIED.value
    assert pending_station.verification_method == VerificationMethod.OSM_MATCH.value
    assert pending_station.verified_at is not None


def test_sync_avoids_recreating_previously_resolved_duplicate_candidate(monkeypatch):
    """Duplicate candidate already present (e.g., dismissed or merged) is NOT recreated on subsequent syncs."""
    db = MagicMock()
    db.scalars.return_value.all.return_value = []
    # First call: StationOsmLink lookup -> None; Second call: DuplicateCandidate lookup -> existing UUID
    db.scalars.return_value.first.side_effect = [None, uuid.uuid4()]

    existing_station = FuelStation(
        id=uuid.uuid4(),
        name="Different Station Name",
        verification_status=VerificationStatus.VERIFIED.value,
        is_active=True,
    )
    monkeypatch.setattr(
        osm_import,
        "find_nearby_duplicate_stations",
        lambda *args, **kwargs: [(existing_station, 35.0)],
    )

    elements = [{"type": "node", "id": 404, "lat": 9.01, "lon": 38.76, "tags": {"name": "Ambiguous Fuel"}}]
    log = SyncLog(id=uuid.uuid4(), trigger_type="scheduled", status="running")

    summary = osm_import.process_osm_elements(db, elements, log)

    assert summary == {"fetched": 1, "inserted": 0, "updated": 0, "skipped": 1, "duplicates": 0}
    added_dups = [call.args[0] for call in db.add.call_args_list if isinstance(call.args[0], DuplicateCandidate)]
    assert added_dups == []


def test_fetch_overpass_elements_retries_and_succeeds(monkeypatch):
    """Scenario 4: Overpass API failures trigger bounded retries before succeeding."""
    monkeypatch.setattr(osm_import.asyncio, "sleep", AsyncMock())
    attempts = 0

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts < 2:
                raise httpx.ReadTimeout("timeout")
            req = httpx.Request("POST", "https://overpass-api.de/api/interpreter")
            return httpx.Response(200, json={"elements": [{"type": "node", "id": 1}]}, request=req)

    monkeypatch.setattr(osm_import.httpx, "AsyncClient", FakeClient)
    elements = asyncio.run(osm_import.fetch_overpass_elements(retries=3))
    assert attempts == 2
    assert elements == [{"type": "node", "id": 1}]


def test_concurrent_sync_blocked_when_running_job_exists(monkeypatch):
    """Scenario 5: Concurrent sync raises RuntimeError when another job is already running."""
    mock_db = MagicMock()
    mock_db.scalars.return_value.first.return_value = SyncLog(
        id=uuid.uuid4(),
        trigger_type="scheduled",
        status=SyncStatus.RUNNING.value,
        started_at=datetime.now(timezone.utc),
    )

    @contextmanager
    def fake_scope():
        yield mock_db

    monkeypatch.setattr(osm_import, "session_scope", fake_scope)

    with pytest.raises(RuntimeError, match="already running"):
        asyncio.run(osm_import.run_osm_import(trigger_type="scheduled"))


# ---------------------------------------------------------------------------
# Part 2 / 6: Community Verification Tests (Scenarios 6-11)
# ---------------------------------------------------------------------------


def test_confirm_station_requires_authentication(client):
    """Scenario 6: Anonymous/unauthenticated station confirmation returns 401."""
    test_client, _ = client
    resp = test_client.post(
        f"/api/stations/{uuid.uuid4()}/confirm",
        json={"decision": "confirm", "lat": 9.0, "lng": 38.75, "gps_accuracy_meters": 10.0},
    )
    assert resp.status_code == 401


def test_creator_cannot_confirm_own_station():
    """Scenario 7: Original station creator cannot confirm their own submission (403)."""
    db = MagicMock()
    creator_id = uuid.uuid4()
    station = FuelStation(
        id=uuid.uuid4(),
        name="My Station",
        added_by=creator_id,
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    profile = Profile(id=creator_id, role=UserRole.DRIVER.value, trust_score=10)
    db.execute.return_value.first.return_value = (station, 10.0)

    with pytest.raises(HTTPException) as exc:
        verification_service.submit_station_confirmation(
            db, station.id, profile, ConfirmationDecision.CONFIRM.value, 9.0, 38.75, 12.0
        )
    assert exc.value.status_code == 403


def test_duplicate_confirmation_by_same_user_rejected():
    """Scenario 8: Same user cannot vote twice on the same station (409)."""
    db = MagicMock()
    station = FuelStation(
        id=uuid.uuid4(),
        name="Bole Fuel",
        added_by=uuid.uuid4(),
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    profile = Profile(id=uuid.uuid4(), role=UserRole.DRIVER.value, trust_score=5)
    db.execute.return_value.first.return_value = (station, 15.0)
    db.scalars.return_value.first.return_value = StationConfirmation(
        id=uuid.uuid4(), station_id=station.id, user_id=profile.id, decision="confirm", distance_meters=15.0
    )

    with pytest.raises(HTTPException) as exc:
        verification_service.submit_station_confirmation(
            db, station.id, profile, ConfirmationDecision.CONFIRM.value, 9.0, 38.75, 10.0
        )
    assert exc.value.status_code == 409


def test_gps_accuracy_and_proximity_validation(monkeypatch):
    """Scenario 9: GPS accuracy >50m returns 422 and PostGIS distance >100m returns 403."""
    monkeypatch.setattr(settings, "confirm_max_distance_meters", 100.0)
    db = MagicMock()
    profile = Profile(id=uuid.uuid4(), role=UserRole.DRIVER.value, trust_score=5)
    station_id = uuid.uuid4()

    # Low GPS accuracy -> 422
    with pytest.raises(HTTPException) as exc_acc:
        verification_service.submit_station_confirmation(
            db, station_id, profile, ConfirmationDecision.CONFIRM.value, 9.0, 38.75, 75.0
        )
    assert exc_acc.value.status_code == 422

    # Too far (>100m) -> 403
    station = FuelStation(
        id=station_id,
        name="Far Station",
        added_by=uuid.uuid4(),
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    db.execute.return_value.first.return_value = (station, 145.0)
    db.scalars.return_value.first.return_value = None

    with pytest.raises(HTTPException) as exc_dist:
        verification_service.submit_station_confirmation(
            db, station_id, profile, ConfirmationDecision.CONFIRM.value, 9.0, 38.75, 10.0
        )
    assert exc_dist.value.status_code == 403


def test_three_confirmations_verify_and_negative_flags_under_review():
    """Scenario 10: 3 positive confirmations verify station; any negative confirmation marks under_review."""
    db = MagicMock()
    station = FuelStation(
        id=uuid.uuid4(),
        name="Community Station",
        added_by=uuid.uuid4(),
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    profile = Profile(id=uuid.uuid4(), role=UserRole.DRIVER.value, trust_score=5)
    db.execute.return_value.first.return_value = (station, 20.0)
    db.scalars.return_value.first.return_value = None

    # 3 confirms -> verified
    db.scalar.side_effect = [3, 0]
    res = verification_service.submit_station_confirmation(
        db, station.id, profile, ConfirmationDecision.CONFIRM.value, 9.0, 38.75, 10.0
    )
    assert res["verification_status"] == VerificationStatus.VERIFIED.value
    assert station.verification_method == VerificationMethod.COMMUNITY.value
    assert res["confirmations"] == 3

    # Negative vote on pending station -> under_review
    station2 = FuelStation(
        id=uuid.uuid4(),
        name="Suspicious Station",
        added_by=uuid.uuid4(),
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    db.execute.return_value.first.return_value = (station2, 20.0)
    db.scalar.side_effect = [1, 1]
    res2 = verification_service.submit_station_confirmation(
        db, station2.id, profile, ConfirmationDecision.REJECT.value, 9.0, 38.75, 10.0
    )
    assert res2["verification_status"] == VerificationStatus.UNDER_REVIEW.value
    assert res2["rejections"] == 1


def test_admin_approve_and_reject_station(client, monkeypatch):
    """Scenario 11: Admin approves or rejects a station via /approve and /reject; PATCH cannot change verification."""
    test_client, mock_db = client
    secret = "test-secret-for-unit-tests-only-123456"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    admin_id = uuid.uuid4()
    admin_profile = Profile(id=admin_id, role=UserRole.ADMIN.value, is_banned=False)
    station_id = uuid.uuid4()
    station = FuelStation(
        id=station_id,
        name="Pending Station",
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )

    mock_db.get.side_effect = lambda model, pk: admin_profile if model is Profile else station
    mock_db.execute.return_value.first.return_value = (station, 9.01, 38.76)

    token = _make_jwt("test-secret-for-unit-tests-only-123456", str(admin_id))
    # PATCH no longer changes verification status: that must go through /approve or /reject
    assert test_client.patch(
        f"/api/admin/stations/{station_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"verification_status": "verified", "reason": "Looks right"},
    ).status_code == 422
    assert station.verification_status == VerificationStatus.PENDING.value

    resp = test_client.post(
        f"/api/admin/stations/{station_id}/approve",
        headers={"Authorization": f"Bearer {token}"},
        json={"reason": "Checked on site"},
    )
    assert resp.status_code == 200
    assert station.verification_status == VerificationStatus.VERIFIED.value
    assert station.verification_method == VerificationMethod.ADMIN.value
    assert station.verified_by == admin_id

    resp_rej = test_client.post(
        f"/api/admin/stations/{station_id}/reject",
        headers={"Authorization": f"Bearer {token}"},
        json={"reason": "Station does not exist"},
    )
    assert resp_rej.status_code == 200
    assert station.verification_status == VerificationStatus.REJECTED.value
    assert station.is_active is False


# ---------------------------------------------------------------------------
# Part 3 / 6: Duplicate Resolution Tests (Scenario 12)
# ---------------------------------------------------------------------------


def test_duplicate_merge_preserves_reports_fuels_confirmations_and_osm_links(monkeypatch):
    """Scenario 12: Merging duplicate candidate preserves StationFuels, FuelReports, confirmations, and OSM links."""
    db = MagicMock()
    admin = Profile(id=uuid.uuid4(), role=UserRole.ADMIN.value)
    existing_id = uuid.uuid4()
    cand_station_id = uuid.uuid4()
    cand_id = uuid.uuid4()

    dc = DuplicateCandidate(
        id=cand_id,
        existing_station_id=existing_id,
        candidate_station_id=cand_station_id,
        osm_id=9991,
        osm_type="node",
        status=DuplicateStatus.PENDING.value,
    )
    existing_station = FuelStation(
        id=existing_id,
        name="Total Bole",
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )
    cand_station = FuelStation(
        id=cand_station_id,
        name="Total Bole Duplicate",
        verification_status=VerificationStatus.PENDING.value,
        is_active=True,
    )

    existing_sf = StationFuel(id=uuid.uuid4(), station_id=existing_id, fuel_type_id=1)
    cand_sf_shared = StationFuel(id=uuid.uuid4(), station_id=cand_station_id, fuel_type_id=1)
    cand_sf_new = StationFuel(id=uuid.uuid4(), station_id=cand_station_id, fuel_type_id=2)
    rep = FuelReport(id=uuid.uuid4(), station_fuel_id=cand_sf_shared.id, user_id=uuid.uuid4())

    dup_user_id = uuid.uuid4()
    unique_user_id = uuid.uuid4()
    conf_dup = StationConfirmation(id=uuid.uuid4(), station_id=cand_station_id, user_id=dup_user_id, decision="confirm", distance_meters=10.0)
    conf_unique = StationConfirmation(id=uuid.uuid4(), station_id=cand_station_id, user_id=unique_user_id, decision="confirm", distance_meters=12.0)
    cand_link = StationOsmLink(id=uuid.uuid4(), station_id=cand_station_id, osm_id=8881, osm_type="way")

    db.scalars.return_value.first.side_effect = [dc, existing_station, None, cand_station]
    db.scalars.return_value.all.side_effect = [
        [cand_link],
        [dup_user_id],
        [conf_dup, conf_unique],
        [existing_sf],
        [cand_sf_shared, cand_sf_new],
        [rep],
    ]

    recompute_mock = MagicMock()
    monkeypatch.setattr(duplicate_service, "recompute_station_fuel_state", recompute_mock)

    res = duplicate_service.resolve_duplicate_merge(db, cand_id, admin, "Merged same station")

    assert res["status"] == DuplicateStatus.MERGED.value
    assert existing_station.verification_status == VerificationStatus.VERIFIED.value
    assert existing_station.verification_method == VerificationMethod.OSM_MATCH.value
    assert cand_station.is_active is False
    assert cand_station.verification_status == VerificationStatus.REJECTED.value
    assert cand_link.station_id == existing_id
    assert conf_unique.station_id == existing_id
    db.delete.assert_any_call(conf_dup)
    assert rep.station_fuel_id == existing_sf.id
    assert cand_sf_new.station_id == existing_id
    db.delete.assert_any_call(cand_sf_shared)
    recompute_mock.assert_called_once()


def test_dismiss_duplicate_candidate_marks_dismissed():
    """Dismissing a duplicate candidate marks it dismissed so future syncs do not recreate it."""
    db = MagicMock()
    admin = Profile(id=uuid.uuid4(), role=UserRole.ADMIN.value)
    cand_id = uuid.uuid4()
    dc = DuplicateCandidate(
        id=cand_id,
        existing_station_id=uuid.uuid4(),
        osm_id=777,
        osm_type="node",
        status=DuplicateStatus.PENDING.value,
    )
    db.get.return_value = dc

    res = duplicate_service.dismiss_duplicate_candidate(db, cand_id, admin, "Separate station across highway")

    assert res["status"] == DuplicateStatus.DISMISSED.value
    assert dc.status == DuplicateStatus.DISMISSED.value
    assert dc.reviewed_by == admin.id
    assert dc.resolution_notes == "Separate station across highway"
