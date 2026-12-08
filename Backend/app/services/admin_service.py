import time
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from geoalchemy2 import Geometry
from geoalchemy2.elements import WKTElement
from sqlalchemy import cast, func, literal_column, or_, select
from sqlalchemy.orm import Session, selectinload
from app.config import settings
from app.timeutils import local_day_start
from app.models import (
    DuplicateCandidate,
    DuplicateStatus,
    FuelReport,
    FuelStation,
    FuelType,
    Profile,
    StationConfirmation,
    StationFuel,
    SyncLog,
    VerificationMethod,
    VerificationStatus,
)
from app.repositories.trust_event_repository import list_user_trust_events
from app.services.audit_service import record_audit_log
from app.services.cache_service import invalidate_station_caches
from app.services.duplicate_service import (
    dismiss_duplicate_candidate,
    resolve_duplicate_merge,
)
from app.services.geo_queries import find_nearby_duplicate_stations
from app.services.reporting_service import serialize_station_fuel
from app.services.reputation_service import (
    get_reputation_level,
    penalize_fake_station,
    reward_verified_station,
    serialize_reputation_summary,
    serialize_trust_event,
)

_DASHBOARD_CACHE: dict[int, tuple[float, dict]] = {}


def invalidate_dashboard_cache() -> None:
    _DASHBOARD_CACHE.clear()
    invalidate_station_caches()


def get_dashboard_stats(db: Session, days: int = 7) -> dict:
    """Return aggregated dashboard overview using SQL aggregate queries + short TTL cache."""
    safe_days = min(max(1, days), 90)
    now_mono = time.monotonic()
    cached = _DASHBOARD_CACHE.get(safe_days)
    if cached and (now_mono - cached[0]) < settings.dashboard_cache_ttl_seconds:
        return cached[1]

    now = datetime.now(timezone.utc)
    today_start = local_day_start(now)
    range_start = now - timedelta(days=safe_days)
    fresh_cutoff = now - timedelta(hours=settings.status_expiry_hours)

    total_stations = db.scalar(select(func.count(FuelStation.id))) or 0
    verified_stations = (
        db.scalar(
            select(func.count(FuelStation.id)).where(
                FuelStation.is_active.is_(True),
                FuelStation.verification_status == VerificationStatus.VERIFIED.value,
            )
        )
        or 0
    )
    pending_stations = (
        db.scalar(
            select(func.count(FuelStation.id)).where(
                FuelStation.is_active.is_(True),
                FuelStation.verification_status.in_(
                    [VerificationStatus.PENDING.value, VerificationStatus.UNDER_REVIEW.value]
                ),
            )
        )
        or 0
    )
    rejected_or_inactive_stations = (
        db.scalar(
            select(func.count(FuelStation.id)).where(
                or_(
                    FuelStation.is_active.is_(False),
                    FuelStation.verification_status == VerificationStatus.REJECTED.value,
                )
            )
        )
        or 0
    )

    registered_users = db.scalar(select(func.count(Profile.id))) or 0
    active_contributors = (
        db.scalar(
            select(func.count(Profile.id)).where(
                Profile.is_banned.is_(False),
                Profile.total_reports > 0,
            )
        )
        or 0
    )
    restricted_or_banned_users = (
        db.scalar(
            select(func.count(Profile.id)).where(
                or_(Profile.is_banned.is_(True), Profile.trust_score < settings.min_trust_for_report)
            )
        )
        or 0
    )

    reports_today = (
        db.scalar(select(func.count(FuelReport.id)).where(FuelReport.created_at >= today_start))
        or 0
    )
    reports_in_range = (
        db.scalar(select(func.count(FuelReport.id)).where(FuelReport.created_at >= range_start))
        or 0
    )

    fresh_stations = (
        db.scalar(
            select(func.count(func.distinct(StationFuel.station_id))).where(
                StationFuel.last_reported_at >= fresh_cutoff
            )
        )
        or 0
    )
    outdated_stations = max(0, int(verified_stations) - int(fresh_stations))

    pending_duplicates = (
        db.scalar(
            select(func.count(DuplicateCandidate.id)).where(
                DuplicateCandidate.status == DuplicateStatus.PENDING.value
            )
        )
        or 0
    )

    latest_sync = db.scalars(
        select(SyncLog).order_by(SyncLog.started_at.desc()).limit(1)
    ).first()

    # Build the expression once with 'day' inlined: a bound "day" parameter is sent as $1/$2/$3,
    # and Postgres then treats SELECT/GROUP BY/ORDER BY as different expressions (GroupingError).
    day_bucket = func.date_trunc(literal_column("'day'"), FuelReport.created_at)
    daily_rows = db.execute(
        select(
            day_bucket.label("day"),
            func.count(FuelReport.id).label("count"),
        )
        .where(FuelReport.created_at >= range_start)
        .group_by(day_bucket)
        .order_by(day_bucket.asc())
    ).all()

    result = {
        "days": safe_days,
        "stations": {
            "total": int(total_stations),
            "verified": int(verified_stations),
            "pending": int(pending_stations),
            "rejected_or_inactive": int(rejected_or_inactive_stations),
            "fresh_fuel": int(fresh_stations),
            "outdated": int(outdated_stations),
        },
        "users": {
            "total": int(registered_users),
            "active_contributors": int(active_contributors),
            "restricted_or_banned": int(restricted_or_banned_users),
        },
        "reports": {
            "today": int(reports_today),
            "in_range": int(reports_in_range),
            "daily_series": [
                {"date": row.day.isoformat() if row.day else "", "count": int(row.count)}
                for row in daily_rows
            ],
        },
        "pending_duplicates": int(pending_duplicates),
        "latest_sync": (
            {
                "id": str(latest_sync.id),
                "trigger_type": latest_sync.trigger_type,
                "status": latest_sync.status,
                "started_at": latest_sync.started_at,
                "finished_at": latest_sync.finished_at,
                "total_fetched": latest_sync.total_fetched,
                "total_inserted": latest_sync.total_inserted,
                "total_updated": latest_sync.total_updated,
                "duplicates_found": latest_sync.duplicates_found,
                "error_message": latest_sync.error_message,
            }
            if latest_sync
            else None
        ),
    }
    _DASHBOARD_CACHE[safe_days] = (now_mono, result)
    return result


def _query_stations_with_filters(
    db: Session, filters: list, limit: int = 25, offset: int = 0
) -> dict:
    safe_limit = min(max(1, limit), 100)
    safe_offset = max(0, offset)
    total = db.scalar(select(func.count(FuelStation.id)).where(*filters)) or 0
    geom = cast(FuelStation.location, Geometry)
    rows = db.execute(
        select(
            FuelStation,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lng"),
        )
        .options(selectinload(FuelStation.station_fuels).selectinload(StationFuel.fuel_type))
        .where(*filters)
        .order_by(FuelStation.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    now = datetime.now(timezone.utc)
    items = [
        {
            "id": str(st.id),
            "name": st.name,
            "brand": st.brand,
            "address": st.address,
            "lat": float(lat),
            "lng": float(lng),
            "source": st.source,
            "verification_status": st.verification_status,
            "verification_method": st.verification_method,
            "is_active": st.is_active,
            "created_at": st.created_at,
            "fuels": [serialize_station_fuel(sf, now=now) for sf in st.station_fuels],
        }
        for st, lat, lng in rows
    ]
    return {"items": items, "total": int(total), "limit": safe_limit, "offset": safe_offset}


def list_admin_stations(
    db: Session,
    *,
    search: str | None = None,
    verification_status: str | None = None,
    source: str | None = None,
    is_active: bool | None = None,
    limit: int = 25,
    offset: int = 0,
) -> dict:
    filters = []
    if search and search.strip():
        q = f"%{search.strip()}%"
        filters.append(or_(FuelStation.name.ilike(q), FuelStation.brand.ilike(q)))
    if verification_status:
        filters.append(FuelStation.verification_status == verification_status)
    if source:
        filters.append(FuelStation.source == source)
    if is_active is not None:
        filters.append(FuelStation.is_active.is_(is_active))
    return _query_stations_with_filters(db, filters, limit=limit, offset=offset)


def list_verified_stations(db: Session, limit: int = 25, offset: int = 0) -> dict:
    return _query_stations_with_filters(
        db,
        [
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
        ],
        limit=limit,
        offset=offset,
    )


def list_inactive_stations(db: Session, limit: int = 25, offset: int = 0) -> dict:
    return _query_stations_with_filters(
        db,
        [
            or_(
                FuelStation.is_active.is_(False),
                FuelStation.verification_status == VerificationStatus.REJECTED.value,
            )
        ],
        limit=limit,
        offset=offset,
    )


def list_fresh_fuel_stations(db: Session, limit: int = 25, offset: int = 0) -> dict:
    fresh_cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.status_expiry_hours)
    fresh_station_ids = select(StationFuel.station_id).where(
        StationFuel.last_reported_at >= fresh_cutoff
    )
    return _query_stations_with_filters(
        db,
        [
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
            FuelStation.id.in_(fresh_station_ids),
        ],
        limit=limit,
        offset=offset,
    )


def list_outdated_fuel_stations(db: Session, limit: int = 25, offset: int = 0) -> dict:
    fresh_cutoff = datetime.now(timezone.utc) - timedelta(hours=settings.status_expiry_hours)
    fresh_station_ids = select(StationFuel.station_id).where(
        StationFuel.last_reported_at >= fresh_cutoff
    )
    return _query_stations_with_filters(
        db,
        [
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
            ~FuelStation.id.in_(fresh_station_ids),
        ],
        limit=limit,
        offset=offset,
    )


def get_admin_station_detail(db: Session, station_id: uuid.UUID) -> dict:
    geom = cast(FuelStation.location, Geometry)
    row = db.execute(
        select(
            FuelStation,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lng"),
        )
        .options(
            selectinload(FuelStation.station_fuels).selectinload(StationFuel.fuel_type),
            selectinload(FuelStation.station_osm_links),
            selectinload(FuelStation.station_confirmations).selectinload(StationConfirmation.user),
            selectinload(FuelStation.added_by_profile),
        )
        .where(FuelStation.id == station_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Station not found.")

    st, lat, lng = row
    now = datetime.now(timezone.utc)
    sf_ids = [sf.id for sf in st.station_fuels]
    recent_reports = []
    if sf_ids:
        reps = db.scalars(
            select(FuelReport)
            .options(selectinload(FuelReport.user))
            .where(FuelReport.station_fuel_id.in_(sf_ids))
            .order_by(FuelReport.created_at.desc())
            .limit(20)
        ).all()
        recent_reports = [
            {
                "id": str(r.id),
                "user_id": str(r.user_id) if r.user_id else None,
                "user_name": r.user.display_name if r.user else None,
                "availability": r.availability,
                "queue_status": r.queue_status,
                "validation_status": r.validation_status,
                "is_valid": r.is_valid,
                "created_at": r.created_at,
            }
            for r in reps
        ]

    return {
        "id": str(st.id),
        "name": st.name,
        "brand": st.brand,
        "address": st.address,
        "lat": float(lat),
        "lng": float(lng),
        "source": st.source,
        "verification_status": st.verification_status,
        "verification_method": st.verification_method,
        "is_active": st.is_active,
        "added_by": (
            {
                "id": str(st.added_by_profile.id),
                "display_name": st.added_by_profile.display_name,
                "trust_score": st.added_by_profile.trust_score,
            }
            if st.added_by_profile
            else None
        ),
        "created_at": st.created_at,
        "fuels": [serialize_station_fuel(sf, now=now) for sf in st.station_fuels],
        "osm_links": [
            {
                "id": str(lnk.id),
                "osm_type": lnk.osm_type,
                "osm_id": lnk.osm_id,
                "last_synced_at": lnk.last_synced_at,
            }
            for lnk in st.station_osm_links
        ],
        "confirmations": [
            {
                "id": str(c.id),
                "user_id": str(c.user_id),
                "user_name": c.user.display_name if c.user else None,
                "user_trust_score": c.user.trust_score if c.user else None,
                "decision": c.decision,
                "distance_meters": c.distance_meters,
                "gps_accuracy_meters": c.gps_accuracy_meters,
                "created_at": c.created_at,
            }
            for c in st.station_confirmations
        ],
        "recent_reports": recent_reports,
    }


def list_admin_pending_stations(db: Session, limit: int = 30, offset: int = 0) -> dict:
    safe_limit = min(max(1, limit), 100)
    safe_offset = max(0, offset)
    filters = [
        FuelStation.is_active.is_(True),
        FuelStation.verification_status.in_(
            [VerificationStatus.PENDING.value, VerificationStatus.UNDER_REVIEW.value]
        ),
    ]
    total = db.scalar(select(func.count(FuelStation.id)).where(*filters)) or 0
    geom = cast(FuelStation.location, Geometry)
    rows = db.execute(
        select(FuelStation, func.ST_Y(geom).label("lat"), func.ST_X(geom).label("lng"))
        .options(
            selectinload(FuelStation.added_by_profile),
            selectinload(FuelStation.station_confirmations).selectinload(StationConfirmation.user),
            selectinload(FuelStation.station_osm_links),
        )
        .where(*filters)
        .order_by(FuelStation.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    items = []
    for st, lat, lng in rows:
        nearby = find_nearby_duplicate_stations(db, float(lat), float(lng), radius_meters=100.0, limit=3)
        items.append(
            {
                "id": str(st.id),
                "name": st.name,
                "brand": st.brand,
                "address": st.address,
                "lat": float(lat),
                "lng": float(lng),
                "verification_status": st.verification_status,
                "created_at": st.created_at,
                "contributor": (
                    {
                        "id": str(st.added_by_profile.id),
                        "display_name": st.added_by_profile.display_name,
                        "trust_score": st.added_by_profile.trust_score,
                    }
                    if st.added_by_profile
                    else None
                ),
                "confirmations": [
                    {
                        "id": str(c.id),
                        "user_id": str(c.user_id),
                        "user_name": c.user.display_name if c.user else None,
                        "decision": c.decision,
                        "distance_meters": c.distance_meters,
                        "gps_accuracy_meters": c.gps_accuracy_meters,
                        "eligible": bool(c.user and not c.user.is_banned),
                    }
                    for c in st.station_confirmations
                ],
                "nearby_matches": [
                    {"id": str(other.id), "name": other.name, "distance_meters": round(dist_m, 1)}
                    for other, dist_m in nearby
                    if other.id != st.id
                ],
                "osm_links": [
                    {"osm_type": lnk.osm_type, "osm_id": lnk.osm_id} for lnk in st.station_osm_links
                ],
            }
        )
    return {"items": items, "total": int(total), "limit": safe_limit, "offset": safe_offset}


def edit_station_admin(
    db: Session,
    *,
    station_id: uuid.UUID,
    payload_dict: dict,
    fuel_codes: list[str] | None,
    reason: str,
    admin_profile: Profile | None,
) -> dict:
    st = db.get(FuelStation, station_id)
    if st is None:
        raise HTTPException(status_code=404, detail="Station not found.")

    prev = {
        "name": st.name,
        "brand": st.brand,
        "address": st.address,
        "is_active": st.is_active,
        "verification_status": st.verification_status,
    }
    lat = payload_dict.pop("lat", None)
    lng = payload_dict.pop("lng", None)
    for k, v in payload_dict.items():
        setattr(st, k, v)
    if lat is not None and lng is not None:
        st.location = WKTElement(f"POINT({lng} {lat})", srid=4326)

    if fuel_codes is not None:
        ft_rows = db.scalars(
            select(FuelType).where(FuelType.code.in_(fuel_codes), FuelType.is_active.is_(True))
        ).all()
        if len(ft_rows) != len(set(fuel_codes)):
            raise HTTPException(status_code=400, detail="One or more fuel_codes are invalid.")
        existing = {
            sf.fuel_type_id: sf
            for sf in db.scalars(select(StationFuel).where(StationFuel.station_id == st.id)).all()
        }
        wanted = {ft.id for ft in ft_rows}
        for ft in ft_rows:
            if ft.id not in existing:
                db.add(StationFuel(station_id=st.id, fuel_type_id=ft.id))
        # Removing a fuel is only allowed when it has no report history, so reports are never lost
        for fuel_type_id, sf in existing.items():
            if fuel_type_id in wanted:
                continue
            has_reports = db.scalar(
                select(FuelReport.id).where(FuelReport.station_fuel_id == sf.id).limit(1)
            )
            if has_reports is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot remove a fuel type that already has reports at this station.",
                )
            db.delete(sf)

    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="station_updated",
        entity_type="fuel_station",
        entity_id=st.id,
        previous_values=prev,
        new_values={
            "name": st.name,
            "brand": st.brand,
            "is_active": st.is_active,
            "verification_status": st.verification_status,
        },
        reason=reason,
    )
    db.commit()
    invalidate_dashboard_cache()
    return {"id": str(st.id), "name": st.name, "is_active": st.is_active, "verification_status": st.verification_status}


def approve_station_admin(
    db: Session, *, station_id: uuid.UUID, admin_profile: Profile | None, reason: str
) -> dict:
    st = db.get(FuelStation, station_id)
    if st is None:
        raise HTTPException(status_code=404, detail="Station not found.")
    prev = {"verification_status": st.verification_status, "is_active": st.is_active}
    now = datetime.now(timezone.utc)
    was_verified = st.verification_status == VerificationStatus.VERIFIED.value
    st.verification_status = VerificationStatus.VERIFIED.value
    st.verification_method = VerificationMethod.ADMIN.value
    st.verified_at = now
    st.is_active = True
    if admin_profile is not None:
        st.verified_by = admin_profile.id
    if not was_verified:
        reward_verified_station(db, st, now=now)

    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="station_approved",
        entity_type="fuel_station",
        entity_id=st.id,
        previous_values=prev,
        new_values={"verification_status": st.verification_status, "is_active": st.is_active},
        reason=reason,
    )
    db.commit()
    invalidate_dashboard_cache()
    return {"id": str(st.id), "verification_status": st.verification_status, "is_active": st.is_active}


def reject_station_admin(
    db: Session,
    *,
    station_id: uuid.UUID,
    admin_profile: Profile | None,
    reason: str,
    is_fake: bool = False,
    mark_under_review: bool = False,
) -> dict:
    st = db.get(FuelStation, station_id)
    if st is None:
        raise HTTPException(status_code=404, detail="Station not found.")
    prev = {"verification_status": st.verification_status, "is_active": st.is_active}
    now = datetime.now(timezone.utc)
    if mark_under_review:
        st.verification_status = VerificationStatus.UNDER_REVIEW.value
        action = "station_marked_under_review"
    else:
        st.verification_status = VerificationStatus.REJECTED.value
        st.is_active = False
        action = "station_rejected_fake" if is_fake else "station_rejected"
        if is_fake:
            penalize_fake_station(db, st, admin_profile=admin_profile, notes=reason, now=now)

    record_audit_log(
        db,
        admin_profile=admin_profile,
        action=action,
        entity_type="fuel_station",
        entity_id=st.id,
        previous_values=prev,
        new_values={"verification_status": st.verification_status, "is_active": st.is_active},
        reason=reason,
    )
    db.commit()
    invalidate_dashboard_cache()
    return {"id": str(st.id), "verification_status": st.verification_status, "is_active": st.is_active}


def _query_users_with_filters(
    db: Session, filters: list, limit: int = 25, offset: int = 0
) -> dict:
    safe_limit = min(max(1, limit), 100)
    safe_offset = max(0, offset)
    total = db.scalar(select(func.count(Profile.id)).where(*filters)) or 0
    rows = db.scalars(
        select(Profile)
        .where(*filters)
        .order_by(Profile.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    items = [
        {
            "id": str(p.id),
            "display_name": p.display_name,
            "phone_number": p.phone_number,
            "role": p.role,
            "trust_score": round(float(p.trust_score), 4),
            "reputation_level": get_reputation_level(float(p.trust_score)),
            "is_banned": p.is_banned,
            "total_reports": p.total_reports,
            "validated_reports": p.validated_reports,
            "invalidated_reports": p.invalidated_reports,
            "verified_stations_added": p.verified_stations_added,
            "successful_confirmations": p.successful_confirmations,
            "created_at": p.created_at,
        }
        for p in rows
    ]
    return {"items": items, "total": int(total), "limit": safe_limit, "offset": safe_offset}


def list_admin_users(
    db: Session,
    *,
    search: str | None = None,
    banned_only: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> dict:
    filters = []
    if banned_only:
        filters.append(Profile.is_banned.is_(True))
    if search and search.strip():
        q = f"%{search.strip()}%"
        filters.append(or_(Profile.display_name.ilike(q), Profile.phone_number.ilike(q)))
    return _query_users_with_filters(db, filters, limit=limit, offset=offset)


def list_active_contributors(db: Session, limit: int = 25, offset: int = 0) -> dict:
    return _query_users_with_filters(
        db,
        [Profile.is_banned.is_(False), Profile.total_reports > 0],
        limit=limit,
        offset=offset,
    )


def list_restricted_users(db: Session, limit: int = 25, offset: int = 0) -> dict:
    return _query_users_with_filters(
        db,
        [or_(Profile.is_banned.is_(True), Profile.trust_score < settings.min_trust_for_report)],
        limit=limit,
        offset=offset,
    )


def get_admin_user_detail(db: Session, user_id: uuid.UUID) -> dict:
    p = db.get(Profile, user_id)
    if p is None:
        raise HTTPException(status_code=404, detail="User profile not found.")
    events, _ = list_user_trust_events(db, user_id, limit=20, offset=0)
    reports = db.scalars(
        select(FuelReport)
        .options(selectinload(FuelReport.station_fuel).selectinload(StationFuel.station))
        .where(FuelReport.user_id == user_id)
        .order_by(FuelReport.created_at.desc())
        .limit(15)
    ).all()
    stations = db.scalars(
        select(FuelStation)
        .where(FuelStation.added_by == user_id)
        .order_by(FuelStation.created_at.desc())
        .limit(15)
    ).all()
    confirmations = db.scalars(
        select(StationConfirmation)
        .where(StationConfirmation.user_id == user_id)
        .order_by(StationConfirmation.created_at.desc())
        .limit(15)
    ).all()

    return {
        "profile": serialize_reputation_summary(p) | {"role": p.role, "phone_number": p.phone_number},
        "trust_history": [serialize_trust_event(ev) for ev in events],
        "recent_reports": [
            {
                "id": str(r.id),
                "station_name": r.station_fuel.station.name if r.station_fuel and r.station_fuel.station else None,
                "availability": r.availability,
                "queue_status": r.queue_status,
                "validation_status": r.validation_status,
                "is_valid": r.is_valid,
                "created_at": r.created_at,
            }
            for r in reports
        ],
        "submitted_stations": [
            {
                "id": str(st.id),
                "name": st.name,
                "verification_status": st.verification_status,
                "created_at": st.created_at,
            }
            for st in stations
        ],
        "station_confirmations": [
            {
                "id": str(c.id),
                "station_id": str(c.station_id),
                "decision": c.decision,
                "distance_meters": c.distance_meters,
                "created_at": c.created_at,
            }
            for c in confirmations
        ],
    }


def set_user_ban_admin(
    db: Session,
    *,
    user_id: uuid.UUID,
    ban: bool,
    admin_profile: Profile | None,
    reason: str,
) -> dict:
    p = db.get(Profile, user_id)
    if p is None:
        raise HTTPException(status_code=404, detail="Profile not found.")
    if admin_profile is not None and p.id == admin_profile.id and ban:
        raise HTTPException(status_code=400, detail="Administrators cannot ban their own account.")

    prev = {"is_banned": p.is_banned}
    p.is_banned = ban
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="user_banned" if ban else "user_unbanned",
        entity_type="profile",
        entity_id=p.id,
        previous_values=prev,
        new_values={"is_banned": p.is_banned},
        reason=reason,
    )
    db.commit()
    invalidate_dashboard_cache()
    return {"status": "banned" if ban else "active", "user_id": str(p.id), "is_banned": p.is_banned}


def resolve_duplicate_admin(
    db: Session,
    *,
    candidate_id: uuid.UUID,
    action: str,
    admin_profile: Profile | None,
    reason: str,
) -> dict:
    if action == "merge":
        res = resolve_duplicate_merge(db, candidate_id, admin_profile, resolution_notes=reason)
        audit_action = "duplicate_merged"
    elif action == "dismiss":
        res = dismiss_duplicate_candidate(db, candidate_id, admin_profile, resolution_notes=reason)
        audit_action = "duplicate_dismissed"
    elif action == "approve_separate":
        dc = db.get(DuplicateCandidate, candidate_id)
        res = dismiss_duplicate_candidate(db, candidate_id, admin_profile, resolution_notes=reason)
        if dc and dc.candidate_station_id is not None:
            cand_st = db.get(FuelStation, dc.candidate_station_id)
            if cand_st is not None:
                cand_st.verification_status = VerificationStatus.VERIFIED.value
                cand_st.verification_method = VerificationMethod.ADMIN.value
                cand_st.verified_at = datetime.now(timezone.utc)
                cand_st.is_active = True
                if admin_profile is not None:
                    cand_st.verified_by = admin_profile.id
                reward_verified_station(db, cand_st)
        audit_action = "duplicate_approved_separate"
    else:
        raise HTTPException(status_code=400, detail="Unsupported duplicate resolution action.")

    record_audit_log(
        db,
        admin_profile=admin_profile,
        action=audit_action,
        entity_type="duplicate_candidate",
        entity_id=candidate_id,
        new_values={"action": action},
        reason=reason,
    )
    db.commit()
    invalidate_dashboard_cache()
    return res

