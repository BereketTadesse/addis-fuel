import asyncio
import re
from datetime import datetime, timedelta, timezone
from typing import Any
import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from app.config import settings
from app.db import session_scope
from app.models import DuplicateCandidate, Station, SyncLog
from app.services.status import haversine_meters

BRAND_PATTERNS = [
    (re.compile(r"total", re.I), "TotalEnergies"),
    (re.compile(r"\bnoc\b|national oil", re.I), "NOC"),
    (re.compile(r"\bola\b|oil ?libya|oilibya", re.I), "OLA Energy"),
    (re.compile(r"yetebaberut|\bybp\b", re.I), "Yetebaberut (YBP)"),
    (re.compile(r"gomeju", re.I), "Gomeju"),
    (re.compile(r"\btaf\b", re.I), "Taf"),
    (re.compile(r"shell", re.I), "Shell"),
    (re.compile(r"kobil", re.I), "Kobil"),
    (re.compile(r"dalol", re.I), "Dalol"),
]


def _detect_brand(*texts: str) -> str:
    for text in texts:
        for pattern, label in BRAND_PATTERNS:
            if text and pattern.search(text):
                return label
    return texts[0].strip() if texts and texts[0].strip() else "Other"


async def _fetch_overpass_with_retry(retries: int = 3) -> list[dict[str, Any]]:
    query = f"""[out:json][timeout:60];
(
  node["amenity"="fuel"]({settings.addis_bbox});
  way["amenity"="fuel"]({settings.addis_bbox});
);
out center tags;"""

    last_err: Exception | None = None
    async with httpx.AsyncClient(timeout=65.0) as client:
        for attempt in range(retries):
            try:
                res = await client.post(
                    settings.overpass_url,
                    data={"data": query},
                    headers={"User-Agent": "addis-fuel-sync/1.0"},
                )
                res.raise_for_status()
                return res.json().get("elements", [])
            except Exception as exc:
                last_err = exc
                if attempt < retries - 1:
                    await asyncio.sleep(2 ** (attempt + 1))

    raise RuntimeError(f"Overpass API failed after {retries} attempts: {last_err}")


async def run_osm_sync(trigger_type: str = "manual") -> dict[str, Any]:
    """One-way OpenStreetMap -> PostgreSQL sync using SQLAlchemy ORM."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)

    with session_scope() as db:
        running = db.scalars(
            select(SyncLog)
            .where(SyncLog.status == "running", SyncLog.started_at > cutoff)
            .limit(1)
        ).first()
        if running:
            raise RuntimeError("An OSM synchronization job is already running.")

        log = SyncLog(trigger_type=trigger_type, status="running")
        db.add(log)
        db.flush()
        log_id = log.id

    fetched = imported = updated = duplicates = 0
    try:
        elements = await _fetch_overpass_with_retry()
        fetched = len(elements)
        now = datetime.now(timezone.utc)

        with session_scope() as db:
            existing_rows = db.scalars(
                select(Station).where(Station.verification_status != "merged")
            ).all()
            by_osm = {
                (r.osm_id, r.osm_type): r
                for r in existing_rows
                if r.osm_id is not None
            }

            for el in elements:
                osm_type = el.get("type")
                if osm_type not in ("node", "way"):
                    continue
                osm_id = int(el["id"])
                tags = el.get("tags") or {}
                lat = el.get("lat") or (el.get("center") or {}).get("lat")
                lng = el.get("lon") or (el.get("center") or {}).get("lon")
                if lat is None or lng is None:
                    continue

                raw_name = (tags.get("name:en") or tags.get("name") or "").strip()
                brand = _detect_brand(
                    tags.get("brand", ""),
                    tags.get("operator", ""),
                    raw_name,
                )[:60]
                name = (raw_name or f"{brand} station")[:120]

                if (osm_id, osm_type) in by_osm:
                    match = by_osm[(osm_id, osm_type)]
                    match.last_synced_at = now
                    match.updated_at = now
                    updated += 1
                    continue

                nearby = None
                nearby_dist = 9999.0
                for row in existing_rows:
                    dist = haversine_meters(float(lat), float(lng), row.lat, row.lng)
                    if dist <= 50.0 and dist < nearby_dist:
                        nearby = row
                        nearby_dist = dist

                if nearby is not None:
                    stmt = (
                        pg_insert(DuplicateCandidate)
                        .values(
                            existing_station_id=nearby.id,
                            osm_id=osm_id,
                            osm_type=osm_type,
                            osm_name=name,
                            osm_brand=brand,
                            osm_lat=float(lat),
                            osm_lng=float(lng),
                            distance_meters=round(nearby_dist, 2),
                        )
                        .on_conflict_do_nothing(
                            index_elements=["existing_station_id", "osm_id", "osm_type"]
                        )
                    )
                    db.execute(stmt)
                    duplicates += 1
                    continue

                db.add(
                    Station(
                        osm_id=osm_id,
                        osm_type=osm_type,
                        source="osm",
                        name=name,
                        brand=brand,
                        lat=float(lat),
                        lng=float(lng),
                        verification_status="approved",
                        last_synced_at=now,
                    )
                )
                imported += 1

            log_row = db.get(SyncLog, log_id)
            if log_row:
                log_row.status = "success"
                log_row.fetched_count = fetched
                log_row.imported_count = imported
                log_row.updated_count = updated
                log_row.duplicate_count = duplicates
                log_row.finished_at = datetime.now(timezone.utc)

        return {
            "log_id": str(log_id),
            "status": "success",
            "fetched": fetched,
            "imported": imported,
            "updated": updated,
            "duplicates": duplicates,
        }
    except Exception as exc:
        with session_scope() as db:
            log_row = db.get(SyncLog, log_id)
            if log_row:
                log_row.status = "failed"
                log_row.error_message = str(exc)[:500]
                log_row.finished_at = datetime.now(timezone.utc)
        raise
