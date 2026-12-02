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
    FuelStation,
    FuelType,
    Profile,
    StationOsmLink,
    SyncLog,
    UserRole,
    VerificationStatus,
)
from app.services.osm_import import extract_osm_station_data, process_osm_elements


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


def test_extract_osm_station_handles_missing_metadata_and_invalid_coords():
    # Minimal OSM node with no name, no brand, no fuel tags -> does not invent fields
    minimal = {"type": "node", "id": 1001, "lat": 9.0108, "lon": 38.7613, "tags": {"amenity": "fuel"}}
    parsed = extract_osm_station_data(minimal)
    assert parsed is not None
    assert parsed["osm_id"] == 1001
    assert parsed["osm_type"] == "node"
    assert parsed["name"] is None
    assert parsed["brand"] is None
    assert parsed["address"] is None
    assert parsed["fuel_codes"] == []

    # Way with center coordinates and explicit fuel tags
    way = {
        "type": "way",
        "id": 2002,
        "center": {"lat": 8.9972, "lon": 38.7868},
        "tags": {
            "name": "NOC Bole",
            "brand": "NOC",
            "addr:street": "Africa Ave",
            "fuel:diesel": "yes",
            "fuel:octane_95": "yes",
        },
    }
    parsed_way = extract_osm_station_data(way)
    assert parsed_way is not None
    assert parsed_way["osm_type"] == "way"
    assert parsed_way["name"] == "NOC Bole"
    assert parsed_way["address"] == "Africa Ave"
    assert set(parsed_way["fuel_codes"]) == {"petrol", "diesel"}

    # Invalid coordinates rejected
    bad_coords = {"type": "node", "id": 3003, "lat": 999.0, "lon": 38.76, "tags": {}}
    assert extract_osm_station_data(bad_coords) is None


def test_process_osm_elements_idempotent_and_duplicate_detection(monkeypatch):
    db = MagicMock()
    db.scalars.return_value.all.return_value = [
        FuelType(id=1, name="Benzine", code="petrol", is_active=True),
        FuelType(id=2, name="Nafta", code="diesel", is_active=True),
    ]

    # Case 1: New station inserted
    db.scalars.return_value.first.return_value = None
    monkeypatch.setattr("app.services.osm_import.find_nearby_duplicate_stations", lambda *a, **kw: [])
    log1 = SyncLog(id=uuid.uuid4(), trigger_type="manual", status="running")
    el = {"type": "node", "id": 5001, "lat": 9.01, "lon": 38.76, "tags": {"name": "Total Meskel"}}
    res1 = process_osm_elements(db, [el], log1)
    assert res1["inserted"] == 1
    assert res1["updated"] == 0
    assert res1["duplicates"] == 0

    # Case 2: Repeated import matches existing StationOsmLink -> updates without duplicate
    existing_station = FuelStation(
        id=uuid.uuid4(),
        name="Total Meskel",
        brand=None,
        source="osm",
        verification_status="verified",
    )
    existing_link = StationOsmLink(
        id=uuid.uuid4(),
        station_id=existing_station.id,
        osm_id=5001,
        osm_type="node",
    )
    db.scalars.return_value.first.return_value = existing_link
    db.get.return_value = existing_station
    log2 = SyncLog(id=uuid.uuid4(), trigger_type="manual", status="running")
    res2 = process_osm_elements(db, [el], log2)
    assert res2["inserted"] == 0
    assert res2["updated"] == 1

    # Case 3: No OSM link match, but nearby station within 50m -> creates duplicate_candidate
    db.scalars.return_value.first.return_value = None
    monkeypatch.setattr(
        "app.services.osm_import.find_nearby_duplicate_stations",
        lambda *a, **kw: [(existing_station, 24.5)],
    )
    log3 = SyncLog(id=uuid.uuid4(), trigger_type="manual", status="running")
    el_dup = {"type": "node", "id": 9999, "lat": 9.0101, "lon": 38.7601, "tags": {"name": "Meskel Dup"}}
    res3 = process_osm_elements(db, [el_dup], log3)
    assert res3["inserted"] == 0
    assert res3["duplicates"] == 1
    assert res3["skipped"] == 1


def test_public_station_and_fuel_type_endpoints(client, monkeypatch):
    c, mock_db = client
    st = FuelStation(
        id=uuid.uuid4(),
        name="Total Bole",
        brand="TotalEnergies",
        address="Africa Ave",
        source="osm",
        verification_status=VerificationStatus.VERIFIED.value,
        is_active=True,
        station_fuels=[],
    )

    monkeypatch.setattr(
        "app.routers.stations.query_stations_paginated",
        lambda *a, **kw: ([(st, 8.9972, 38.7868)], 1),
    )
    res = c.get("/api/stations")
    assert res.status_code == 200
    assert res.json()["total"] == 1
    assert res.json()["items"][0]["name"] == "Total Bole"

    monkeypatch.setattr(
        "app.routers.stations.query_nearby_stations",
        lambda *a, **kw: [(st, 8.9972, 38.7868, 320.4)],
    )
    nearby = c.get("/api/stations/nearby?lat=8.998&lng=38.787&radius_meters=5000")
    assert nearby.status_code == 200
    assert nearby.json()[0]["distance_meters"] == 320.4

    # Pending/unknown station returns 404 on public detail endpoint
    monkeypatch.setattr("app.routers.stations.query_station_by_id", lambda *a, **kw: None)
    assert c.get(f"/api/stations/{uuid.uuid4()}").status_code == 404

    mock_db.scalars.return_value.all.return_value = [
        FuelType(id=1, name="Benzine", code="petrol", is_active=True),
        FuelType(id=2, name="Nafta", code="diesel", is_active=True),
    ]
    ft_res = c.get("/api/fuel-types")
    assert ft_res.status_code == 200
    assert [f["code"] for f in ft_res.json()] == ["petrol", "diesel"]


def test_station_submission_requires_auth_and_saves_pending(client, monkeypatch):
    c, mock_db = client

    # Unauthenticated guest rejected
    guest = c.post(
        "/api/stations",
        json={"name": "New Station", "lat": 9.01, "lng": 38.76},
    )
    assert guest.status_code == 401

    secret = "test-super-secret-jwt-key-32-chars-min"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    uid = uuid.uuid4()
    mock_db.get.return_value = Profile(
        id=uid, display_name="Driver", role="driver", trust_score=0.5, is_banned=False
    )
    monkeypatch.setattr("app.routers.stations.enforce_station_submit_limit", lambda *a, **kw: None)
    monkeypatch.setattr("app.routers.stations.find_nearby_duplicate_stations", lambda *a, **kw: [])

    token = _make_jwt(secret, str(uid))
    res = c.post(
        "/api/stations",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Gomeju Bole", "brand": "Gomeju", "lat": 9.001, "lng": 38.784},
    )
    assert res.status_code == 201
    assert res.json()["verification_status"] == "pending"
    assert res.json()["source"] == "community"


def test_admin_station_permissions_and_soft_delete(client, monkeypatch):
    c, mock_db = client
    secret = "test-super-secret-jwt-key-32-chars-min"
    monkeypatch.setattr(settings, "supabase_jwt_secret", secret)
    monkeypatch.setattr(settings, "supabase_url", "https://demo-project.supabase.co")

    driver_uid = uuid.uuid4()
    admin_uid = uuid.uuid4()
    station_id = uuid.uuid4()

    station = FuelStation(
        id=station_id,
        name="Old Station",
        source="community",
        verification_status="pending",
        is_active=True,
    )

    # Driver rejected (403)
    mock_db.get.return_value = Profile(
        id=driver_uid, role=UserRole.DRIVER.value, trust_score=0.5, is_banned=False
    )
    driver_token = _make_jwt(secret, str(driver_uid))
    assert (
        c.patch(
            f"/api/admin/stations/{station_id}",
            headers={"Authorization": f"Bearer {driver_token}"},
            json={"name": "Renamed", "reason": "Fix name"},
        ).status_code
        == 403
    )
    assert (
        c.delete(
            f"/api/admin/stations/{station_id}",
            headers={"Authorization": f"Bearer {driver_token}"},
        ).status_code
        == 403
    )

    # Admin allowed -> soft delete sets is_active=False
    admin_profile = Profile(
        id=admin_uid, role=UserRole.ADMIN.value, trust_score=1.0, is_banned=False
    )
    mock_db.get.side_effect = lambda model, pk: admin_profile if model is Profile else station
    admin_token = _make_jwt(secret, str(admin_uid))
    # A reason is required
    assert c.delete(
        f"/api/admin/stations/{station_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    ).status_code == 422
    del_res = c.delete(
        f"/api/admin/stations/{station_id}",
        headers={"Authorization": f"Bearer {admin_token}"},
        params={"reason": "Station closed permanently"},
    )
    assert del_res.status_code == 200
    assert del_res.json()["is_active"] is False
    assert station.is_active is False

