import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any
import httpx
from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.config import settings
from app.db import session_scope
from app.models import (
    DuplicateCandidate,
    DuplicateStatus,
    FuelAvailabilityStatus,
    FuelStation,
    FuelType,
    QueueStatus,
    StationFuel,
    StationOsmLink,
    StationSource,
    SyncLog,
    SyncStatus,
    SyncTriggerType,
    VerificationMethod,
    VerificationStatus,
)
from app.services.cache_service import invalidate_station_caches
from app.services.geo_queries import find_nearby_duplicate_stations
from app.services.reputation_service import reward_verified_station

PETROL_TAG_KEYS = ("fuel:octane_95", "fuel:octane_91", "fuel:octane_98", "fuel:petrol", "fuel:benzine")
DIESEL_TAG_KEYS = ("fuel:diesel", "fuel:nafta")


def _name_similarity(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a.strip().lower(), b.strip().lower()).ratio()


def extract_osm_station_data(element: dict[str, Any]) -> dict[str, Any] | None:
    """Extract normalized station metadata from an OSM Overpass element without inventing missing fields."""
    osm_type = element.get("type")
    if osm_type not in ("node", "way", "relation"):
        return None

    try:
        osm_id = int(element["id"])
    except (KeyError, TypeError, ValueError):
        return None

    lat = element.get("lat") if element.get("lat") is not None else (element.get("center") or {}).get("lat")
    lng = element.get("lon") if element.get("lon") is not None else (element.get("center") or {}).get("lon")
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None

    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lng_f <= 180.0):
        return None

    tags: dict[str, Any] = element.get("tags") or {}

    def _clean(val: Any, max_len: int) -> str | None:
        if not isinstance(val, str):
            return None
        s = val.strip()
        return s[:max_len] if s else None

    name = _clean(tags.get("name:en"), 150) or _clean(tags.get("name"), 150)
    brand = _clean(tags.get("brand"), 100) or _clean(tags.get("operator"), 100)

    addr_parts = [
        _clean(tags.get("addr:street"), 100),
        _clean(tags.get("addr:subcity"), 60) or _clean(tags.get("addr:district"), 60),
        _clean(tags.get("addr:city"), 60),
    ]
    address = ", ".join([p for p in addr_parts if p]) or None

    fuel_codes: list[str] = []
    if any(str(tags.get(k, "")).lower() == "yes" for k in PETROL_TAG_KEYS):
        fuel_codes.append("petrol")
    if any(str(tags.get(k, "")).lower() == "yes" for k in DIESEL_TAG_KEYS):
        fuel_codes.append("diesel")

    osm_version = element.get("version")
    try:
        osm_version_int = int(osm_version) if osm_version is not None else None
    except (TypeError, ValueError):
        osm_version_int = None

    return {
        "osm_id": osm_id,
        "osm_type": osm_type,
        "osm_version": osm_version_int,
        "name": name,
        "brand": brand,
        "address": address,
        "lat": lat_f,
        "lng": lng_f,
        "fuel_codes": fuel_codes,
        "osm_tags": tags,
    }


async def fetch_overpass_elements(retries: int = 3) -> list[dict[str, Any]]:
    query = f"""[out:json][timeout:60];
(
  node["amenity"="fuel"]({settings.addis_bbox});
  way["amenity"="fuel"]({settings.addis_bbox});
  relation["amenity"="fuel"]({settings.addis_bbox});
);
out center tags;"""

    last_err: Exception | None = None
    async with httpx.AsyncClient(timeout=65.0) as client:
        for attempt in range(retries):
            try:
                res = await client.post(
                    settings.overpass_url,
                    data={"data": query},
                    headers={"User-Agent": "addis-fuel-tracker/1.0"},
                )
                res.raise_for_status()
                data = res.json()
                return data.get("elements", [])
            except Exception as exc:
                last_err = exc
                if attempt < retries - 1:
                    await asyncio.sleep(2 ** (attempt + 1))

    raise RuntimeError(f"Overpass API failed after {retries} attempts: {last_err}")


def process_osm_elements(
    db: Session,
    elements: list[dict[str, Any]],
    sync_log: SyncLog,
) -> dict[str, int]:
    """Idempotently import/sync OSM elements into PostgreSQL without deleting missing stations or overwriting reports."""
    now = datetime.now(timezone.utc)
    fuel_type_map = {
        ft.code: ft
        for ft in db.scalars(select(FuelType).where(FuelType.is_active.is_(True))).all()
    }

    fetched = len(elements)
    inserted = updated = skipped = duplicates = 0

    for el in elements:
        parsed = extract_osm_station_data(el)
        if parsed is None:
            skipped += 1
            continue

        # 1. Match exact (osm_type, osm_id) in station_osm_links first
        existing_link = db.scalars(
            select(StationOsmLink).where(
                StationOsmLink.osm_type == parsed["osm_type"],
                StationOsmLink.osm_id == parsed["osm_id"],
            )
        ).first()

        if existing_link is not None:
            existing_link.last_synced_at = now
            existing_link.osm_version = parsed["osm_version"]
            existing_link.osm_tags = parsed["osm_tags"]

            station = db.get(FuelStation, existing_link.station_id)
            if station is not None:
                if station.name is None and parsed["name"]:
                    station.name = parsed["name"]
                if station.brand is None and parsed["brand"]:
                    station.brand = parsed["brand"]
                if station.address is None and parsed["address"]:
                    station.address = parsed["address"]
            updated += 1
            continue

        # 2. Check nearby stations within 50m radius using PostGIS
        nearby = find_nearby_duplicate_stations(
            db,
            parsed["lat"],
            parsed["lng"],
            radius_meters=settings.duplicate_radius_meters,
            limit=1,
        )
        if nearby:
            existing_station, dist_m = nearby[0]
            sim = _name_similarity(existing_station.name, parsed["name"])

            # Reliable OSM match (close <=25m AND strong name match >=0.85) can verify a pending community station
            if (
                existing_station.verification_status == VerificationStatus.PENDING.value
                and dist_m <= 25.0
                and sim >= 0.85
            ):
                existing_station.verification_status = VerificationStatus.VERIFIED.value
                existing_station.verification_method = VerificationMethod.OSM_MATCH.value
                existing_station.verified_at = now
                reward_verified_station(db, existing_station, now=now)
                db.add(
                    StationOsmLink(
                        station_id=existing_station.id,
                        osm_id=parsed["osm_id"],
                        osm_type=parsed["osm_type"],
                        osm_version=parsed["osm_version"],
                        osm_tags=parsed["osm_tags"],
                        last_synced_at=now,
                    )
                )
                updated += 1
                continue

            # Never merge solely on distance, and never recreate previously resolved/pending duplicate candidates
            already_recorded = db.scalars(
                select(DuplicateCandidate.id).where(
                    DuplicateCandidate.existing_station_id == existing_station.id,
                    DuplicateCandidate.osm_type == parsed["osm_type"],
                    DuplicateCandidate.osm_id == parsed["osm_id"],
                )
            ).first()
            if already_recorded is None:
                db.add(
                    DuplicateCandidate(
                        existing_station_id=existing_station.id,
                        osm_id=parsed["osm_id"],
                        osm_type=parsed["osm_type"],
                        candidate_name=parsed["name"],
                        candidate_brand=parsed["brand"],
                        candidate_location=WKTElement(
                            f"POINT({parsed['lng']} {parsed['lat']})", srid=4326
                        ),
                        distance_meters=round(dist_m, 2),
                        similarity_score=round(sim, 3) if sim > 0 else None,
                        status=DuplicateStatus.PENDING.value,
                    )
                )
                duplicates += 1
            skipped += 1
            continue

        # 3. Insert new station + OSM link + only explicitly supported StationFuel rows
        station = FuelStation(
            name=parsed["name"],
            brand=parsed["brand"],
            address=parsed["address"],
            location=WKTElement(f"POINT({parsed['lng']} {parsed['lat']})", srid=4326),
            source=StationSource.OSM.value,
            verification_status=VerificationStatus.VERIFIED.value,
            verification_method=VerificationMethod.OSM_IMPORT.value,
            verified_at=now,
            is_active=True,
        )
        db.add(station)
        db.flush()

        db.add(
            StationOsmLink(
                station_id=station.id,
                osm_id=parsed["osm_id"],
                osm_type=parsed["osm_type"],
                osm_version=parsed["osm_version"],
                osm_tags=parsed["osm_tags"],
                last_synced_at=now,
            )
        )

        for code in parsed["fuel_codes"]:
            ft = fuel_type_map.get(code)
            if ft is not None:
                db.add(
                    StationFuel(
                        station_id=station.id,
                        fuel_type_id=ft.id,
                        current_status=FuelAvailabilityStatus.UNKNOWN.value,
                        queue_status=QueueStatus.UNKNOWN.value,
                    )
                )

        inserted += 1

    sync_log.total_fetched = fetched
    sync_log.total_inserted = inserted
    sync_log.total_updated = updated
    sync_log.total_skipped = skipped
    sync_log.duplicates_found = duplicates
    sync_log.status = SyncStatus.SUCCESS.value
    sync_log.finished_at = datetime.now(timezone.utc)

    return {
        "fetched": fetched,
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "duplicates": duplicates,
    }


# Arbitrary constant key for the Postgres advisory lock that serialises sync starts.
SYNC_ADVISORY_LOCK_KEY = 72_310_501
SYNC_STALE_AFTER = timedelta(minutes=15)


def _start_sync_log(trigger_type: str) -> uuid.UUID:
    """Atomically check that no sync is running and insert a RUNNING log row.

    The transaction-scoped advisory lock makes check-then-insert atomic across processes: a
    concurrent caller either fails to take the lock or, once we commit, sees our RUNNING row.
    """
    cutoff = datetime.now(timezone.utc) - SYNC_STALE_AFTER
    with session_scope() as db:
        got_lock = db.scalar(select(func.pg_try_advisory_xact_lock(SYNC_ADVISORY_LOCK_KEY)))
        if not got_lock:
            raise RuntimeError("An OSM synchronization job is already running.")
        running = db.scalars(
            select(SyncLog.id)
            .where(SyncLog.status == SyncStatus.RUNNING.value, SyncLog.started_at > cutoff)
            .limit(1)
        ).first()
        if running is not None:
            raise RuntimeError("An OSM synchronization job is already running.")

        log = SyncLog(trigger_type=trigger_type, status=SyncStatus.RUNNING.value)
        db.add(log)
        db.flush()
        return log.id


def _process_sync(log_id: uuid.UUID, elements: list[dict[str, Any]]) -> dict[str, int]:
    with session_scope() as db:
        log = db.get(SyncLog, log_id)
        if log is None:
            raise RuntimeError(f"Sync log {log_id} disappeared.")
        return process_osm_elements(db, elements, log)


def _mark_sync_failed(log_id: uuid.UUID, error: str) -> None:
    with session_scope() as db:
        log = db.get(SyncLog, log_id)
        if log is not None:
            log.status = SyncStatus.FAILED.value
            log.error_message = error[:500]
            log.finished_at = datetime.now(timezone.utc)


async def run_osm_import(trigger_type: str = SyncTriggerType.MANUAL.value) -> dict[str, Any]:
    """Fetch from Overpass (async) and persist (in a worker thread, never on the event loop)."""
    log_id = await asyncio.to_thread(_start_sync_log, trigger_type)
    try:
        elements = await fetch_overpass_elements()
        summary = await asyncio.to_thread(_process_sync, log_id, elements)
        invalidate_station_caches()
        return {"log_id": str(log_id), "status": "success", **summary}
    except Exception as exc:
        await asyncio.to_thread(_mark_sync_failed, log_id, str(exc))
        raise
