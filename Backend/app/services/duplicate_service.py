import uuid
from datetime import datetime, timezone
from fastapi import HTTPException
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session, aliased
from app.models import (
    DuplicateCandidate,
    DuplicateStatus,
    FuelReport,
    FuelStation,
    Profile,
    StationConfirmation,
    StationFuel,
    StationOsmLink,
    VerificationMethod,
    VerificationStatus,
)
from app.services.protection import recompute_station_fuel_state


def list_duplicate_candidates(
    db: Session,
    status: str = DuplicateStatus.PENDING.value,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    safe_limit = min(max(1, limit), 200)
    safe_offset = max(0, offset)

    existing_alias = aliased(FuelStation)
    candidate_alias = aliased(FuelStation)

    ex_geom = cast(existing_alias.location, Geometry)
    cand_geom = cast(DuplicateCandidate.candidate_location, Geometry)

    rows = db.execute(
        select(
            DuplicateCandidate,
            existing_alias,
            func.ST_Y(ex_geom).label("ex_lat"),
            func.ST_X(ex_geom).label("ex_lng"),
            candidate_alias,
            func.ST_Y(cand_geom).label("cand_lat"),
            func.ST_X(cand_geom).label("cand_lng"),
        )
        .join(existing_alias, existing_alias.id == DuplicateCandidate.existing_station_id)
        .outerjoin(candidate_alias, candidate_alias.id == DuplicateCandidate.candidate_station_id)
        .where(DuplicateCandidate.status == status)
        .order_by(DuplicateCandidate.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    return [
        {
            "id": str(dc.id),
            "status": dc.status,
            "distance_meters": dc.distance_meters,
            "similarity_score": dc.similarity_score,
            "existing_station": {
                "id": str(ex.id),
                "name": ex.name,
                "brand": ex.brand,
                "source": ex.source,
                "verification_status": ex.verification_status,
                "lat": float(ex_lat),
                "lng": float(ex_lng),
            },
            "candidate": {
                "candidate_station_id": str(cand_st.id) if cand_st else None,
                "osm_id": dc.osm_id,
                "osm_type": dc.osm_type,
                "name": cand_st.name if cand_st else dc.candidate_name,
                "brand": cand_st.brand if cand_st else dc.candidate_brand,
                "source": cand_st.source if cand_st else "osm",
                "lat": float(cand_lat),
                "lng": float(cand_lng),
            },
            "created_at": dc.created_at,
        }
        for dc, ex, ex_lat, ex_lng, cand_st, cand_lat, cand_lng in rows
    ]


def resolve_duplicate_merge(
    db: Session,
    candidate_id: uuid.UUID,
    admin_profile: Profile | None,
    resolution_notes: str | None = None,
) -> dict:
    """Safely link OSM objects or merge a candidate station into existing_station, preserving all history."""
    dc = db.scalars(
        select(DuplicateCandidate).where(DuplicateCandidate.id == candidate_id).with_for_update()
    ).first()
    if dc is None:
        raise HTTPException(status_code=404, detail="Duplicate candidate not found.")
    if dc.status != DuplicateStatus.PENDING.value:
        raise HTTPException(status_code=409, detail=f"Candidate already {dc.status}.")

    existing = db.scalars(
        select(FuelStation).where(FuelStation.id == dc.existing_station_id).with_for_update()
    ).first()
    if existing is None:
        raise HTTPException(status_code=404, detail="Existing station not found.")

    now = datetime.now(timezone.utc)

    # 1. Link OSM reference if present and not already linked
    if dc.osm_id is not None and dc.osm_type is not None:
        link_exists = db.scalars(
            select(StationOsmLink).where(
                StationOsmLink.osm_type == dc.osm_type,
                StationOsmLink.osm_id == dc.osm_id,
            )
        ).first()
        if link_exists is None:
            db.add(
                StationOsmLink(
                    station_id=existing.id,
                    osm_id=dc.osm_id,
                    osm_type=dc.osm_type,
                    last_synced_at=now,
                )
            )
        if existing.verification_status == VerificationStatus.PENDING.value:
            existing.verification_status = VerificationStatus.VERIFIED.value
            existing.verification_method = VerificationMethod.OSM_MATCH.value
            existing.verified_at = now
            if admin_profile is not None:
                existing.verified_by = admin_profile.id

    # 2. If candidate_station_id exists, merge its fuels, reports, confirmations, and OSM links safely
    if dc.candidate_station_id is not None:
        cand_st = db.scalars(
            select(FuelStation).where(FuelStation.id == dc.candidate_station_id).with_for_update()
        ).first()
        if cand_st is not None and cand_st.id != existing.id:
            # Reassign OSM links without duplicating
            cand_links = db.scalars(
                select(StationOsmLink).where(StationOsmLink.station_id == cand_st.id)
            ).all()
            for lnk in cand_links:
                lnk.station_id = existing.id

            # Reassign confirmations without duplicating (station_id, user_id)
            existing_conf_users = set(
                db.scalars(
                    select(StationConfirmation.user_id).where(
                        StationConfirmation.station_id == existing.id
                    )
                ).all()
            )
            cand_confs = db.scalars(
                select(StationConfirmation).where(StationConfirmation.station_id == cand_st.id)
            ).all()
            for conf in cand_confs:
                if conf.user_id in existing_conf_users:
                    db.delete(conf)
                else:
                    conf.station_id = existing.id
                    existing_conf_users.add(conf.user_id)

            # Merge StationFuels & preserve all FuelReports, then recalculate aggregate state
            existing_fuels_by_type = {
                sf.fuel_type_id: sf
                for sf in db.scalars(
                    select(StationFuel).where(StationFuel.station_id == existing.id)
                ).all()
            }
            cand_fuels = db.scalars(
                select(StationFuel).where(StationFuel.station_id == cand_st.id)
            ).all()
            for c_sf in cand_fuels:
                target_sf = existing_fuels_by_type.get(c_sf.fuel_type_id)
                if target_sf is None:
                    c_sf.station_id = existing.id
                    existing_fuels_by_type[c_sf.fuel_type_id] = c_sf
                else:
                    cand_reports = db.scalars(
                        select(FuelReport).where(FuelReport.station_fuel_id == c_sf.id)
                    ).all()
                    for rep in cand_reports:
                        rep.station_fuel_id = target_sf.id
                    db.flush()
                    recompute_station_fuel_state(db, target_sf, now=now)
                    db.delete(c_sf)

            cand_st.is_active = False
            cand_st.verification_status = VerificationStatus.REJECTED.value

    dc.status = DuplicateStatus.MERGED.value
    dc.reviewed_by = admin_profile.id if admin_profile else None
    dc.reviewed_at = now
    dc.resolution_notes = resolution_notes
    # No commit here: the caller commits together with its audit log entry (one transaction).
    db.flush()

    return {
        "candidate_id": str(dc.id),
        "status": dc.status,
        "merged_into_station_id": str(existing.id),
    }


def dismiss_duplicate_candidate(
    db: Session,
    candidate_id: uuid.UUID,
    admin_profile: Profile | None,
    resolution_notes: str | None = None,
) -> dict:
    dc = db.get(DuplicateCandidate, candidate_id)
    if dc is None:
        raise HTTPException(status_code=404, detail="Duplicate candidate not found.")
    if dc.status != DuplicateStatus.PENDING.value:
        raise HTTPException(status_code=409, detail=f"Candidate already {dc.status}.")

    dc.status = DuplicateStatus.DISMISSED.value
    dc.reviewed_by = admin_profile.id if admin_profile else None
    dc.reviewed_at = datetime.now(timezone.utc)
    dc.resolution_notes = resolution_notes
    # No commit here: the caller commits together with its audit log entry (one transaction).
    db.flush()
    return {"candidate_id": str(dc.id), "status": dc.status}

