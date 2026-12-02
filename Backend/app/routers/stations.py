from datetime import datetime, timedelta, timezone
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from geoalchemy2.elements import WKTElement
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.dependencies.auth import require_trusted_user
from app.models import (
    FuelAvailabilityStatus,
    FuelStation,
    FuelType,
    Profile,
    QueueStatus,
    StationFuel,
    StationSource,
    VerificationStatus,
)
from app.schemas.stations import (
    PaginatedStationsResponse,
    PendingStationResponse,
    StationConfirmationResponse,
    StationCreateDTO,
    StationFuelResponse,
    StationResponse,
    StationSubmissionResponse,
)
from app.schemas import ConfirmReportCreate, StationConfirmCreate, StationReportCreate
from app.services.reporting_service import (
    confirm_existing_report_service,
    get_station_status_service,
    submit_fuel_report_service,
)
from app.services.geo_queries import (
    MAX_LIMIT,
    MAX_RADIUS_METERS,
    find_nearby_duplicate_stations,
    query_nearby_stations,
    query_station_by_id,
    query_stations_paginated,
)
from app.services.cache_service import invalidate_station_caches, public_cache
from app.services.protection import enforce_station_submit_limit
from app.services.rate_limit import rate_limit_dependency, write_rate_limit
from app.services.verification_service import (
    get_nearby_pending_stations,
    submit_station_confirmation,
)

router = APIRouter(prefix="/api/stations", tags=["Stations"])


def _format_fuel_state(sf: StationFuel, now: datetime) -> StationFuelResponse:
    expiry = timedelta(hours=settings.status_expiry_hours)
    avail = sf.current_status
    if sf.last_reported_at is None or (now - sf.last_reported_at) > expiry:
        avail = FuelAvailabilityStatus.UNKNOWN.value

    queue = sf.queue_status
    q_len = sf.queue_length
    wait_min = sf.waiting_minutes
    if sf.queue_updated_at is None or (now - sf.queue_updated_at) > expiry:
        queue = QueueStatus.UNKNOWN.value
        q_len = None
        wait_min = None

    return StationFuelResponse(
        station_fuel_id=str(sf.id),
        fuel_code=sf.fuel_type.code,
        fuel_name=sf.fuel_type.name,
        availability=avail,
        queue_status=queue,
        queue_length=q_len,
        waiting_minutes=wait_min,
        confidence_score=sf.confidence_score if avail != "unknown" else None,
        has_conflicting_reports=sf.has_conflicting_reports if avail != "unknown" else False,
        last_reported_at=sf.last_reported_at,
        queue_updated_at=sf.queue_updated_at,
    )


def _to_station_response(
    st: FuelStation,
    lat: float,
    lng: float,
    now: datetime,
    distance_meters: float | None = None,
) -> StationResponse:
    return StationResponse(
        id=str(st.id),
        name=st.name,
        brand=st.brand,
        address=st.address,
        lat=lat,
        lng=lng,
        source=st.source,
        verification_status=st.verification_status,
        distance_meters=round(distance_meters, 1) if distance_meters is not None else None,
        fuels=[_format_fuel_state(sf, now) for sf in st.station_fuels],
    )


def _parse_bbox(bbox_str: str | None) -> tuple[float, float, float, float] | None:
    if not bbox_str:
        return None
    parts = [p.strip() for p in bbox_str.split(",")]
    if len(parts) != 4:
        raise HTTPException(status_code=400, detail="bbox must be 'min_lat,min_lng,max_lat,max_lng'.")
    try:
        min_lat, min_lng, max_lat, max_lng = (float(p) for p in parts)
    except ValueError:
        raise HTTPException(status_code=400, detail="bbox values must be valid numbers.")
    if min_lat >= max_lat or min_lng >= max_lng:
        raise HTTPException(status_code=400, detail="bbox min coordinates must be less than max coordinates.")
    return min_lat, min_lng, max_lat, max_lng


@router.get(
    "",
    response_model=PaginatedStationsResponse,
    summary="List active verified fuel stations (Public)",
    dependencies=[Depends(rate_limit_dependency("public_map", lambda: settings.rate_limit_public_map_per_min))],
)
def list_stations(
    response: Response,
    limit: int = Query(default=100, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    bbox: str | None = Query(default=None, description="Optional 'min_lat,min_lng,max_lat,max_lng'"),
    db: Session = Depends(get_db),
):
    parsed_bbox = _parse_bbox(bbox)
    response.headers["Cache-Control"] = "public, max-age=30"
    cache_key = f"stations:list:{limit}:{offset}:{bbox or 'all'}"

    def _load():
        rows, total = query_stations_paginated(db, limit=limit, offset=offset, bbox=parsed_bbox)
        now = datetime.now(timezone.utc)
        return PaginatedStationsResponse(
            items=[_to_station_response(st, lat, lng, now) for st, lat, lng in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    return public_cache.get_or_set(cache_key, settings.cache_availability_ttl_seconds, _load)


@router.get(
    "/nearby",
    response_model=list[StationResponse],
    summary="Find nearby verified fuel stations sorted by distance (Public)",
    dependencies=[Depends(rate_limit_dependency("nearby_search", lambda: settings.rate_limit_nearby_per_min))],
)
def nearby_stations(
    response: Response,
    lat: float = Query(..., ge=-90, le=90),
    lng: float = Query(..., ge=-180, le=180),
    radius_meters: float = Query(default=5000.0, ge=100.0, le=MAX_RADIUS_METERS),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "public, max-age=30"
    cache_key = f"stations:nearby:{round(lat, 3)}:{round(lng, 3)}:{int(radius_meters)}:{limit}:{offset}"

    def _load():
        rows = query_nearby_stations(
            db, lat=lat, lng=lng, radius_meters=radius_meters, limit=limit, offset=offset
        )
        now = datetime.now(timezone.utc)
        return [_to_station_response(st, st_lat, st_lng, now, dist) for st, st_lat, st_lng, dist in rows]

    return public_cache.get_or_set(cache_key, settings.cache_availability_ttl_seconds, _load)


@router.get(
    "/pending",
    response_model=list[PendingStationResponse],
    summary="Find nearby pending stations requiring verification",
)
def nearby_pending_stations(
    lat: float = Query(..., ge=-90, le=90),
    lng: float = Query(..., ge=-180, le=180),
    radius_meters: float = Query(default=5000.0, ge=100.0, le=MAX_RADIUS_METERS),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return get_nearby_pending_stations(
        db, lat=lat, lng=lng, radius_meters=radius_meters, limit=limit, offset=offset
    )


@router.get(
    "/{station_id}",
    response_model=StationResponse,
    summary="Get active verified fuel station details (Public)",
    dependencies=[Depends(rate_limit_dependency("station_detail", lambda: settings.rate_limit_station_detail_per_min))],
)
def get_station(station_id: str, response: Response, db: Session = Depends(get_db)):
    try:
        st_uuid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")

    response.headers["Cache-Control"] = "public, max-age=30"

    def _load():
        result = query_station_by_id(db, st_uuid)
        if result is None:
            raise HTTPException(status_code=404, detail="Station not found.")
        st, lat, lng = result
        return _to_station_response(st, lat, lng, datetime.now(timezone.utc))

    return public_cache.get_or_set(
        f"stations:detail:{st_uuid}", settings.cache_station_detail_ttl_seconds, _load
    )


@router.post(
    "",
    response_model=StationSubmissionResponse,
    status_code=201,
    summary="Submit a missing fuel station (Auth required)",
    dependencies=[Depends(write_rate_limit("station_submit"))],
)
def submit_station(
    payload: StationCreateDTO,
    profile: Profile = Depends(require_trusted_user(settings.min_trust_for_station_submit)),
    db: Session = Depends(get_db),
):
    enforce_station_submit_limit(db, profile.id)

    nearby = find_nearby_duplicate_stations(
        db, payload.lat, payload.lng, radius_meters=settings.duplicate_radius_meters, limit=1
    )
    if nearby:
        existing_st, dist_m = nearby[0]
        raise HTTPException(
            status_code=409,
            detail=(
                f"A fuel station ({existing_st.name or 'Unnamed'}) already exists "
                f"{round(dist_m)}m away."
            ),
        )

    fuel_types: list[FuelType] = []
    if payload.fuel_codes:
        fuel_types = db.scalars(
            select(FuelType).where(
                FuelType.code.in_(payload.fuel_codes), FuelType.is_active.is_(True)
            )
        ).all()
        if len(fuel_types) != len(set(payload.fuel_codes)):
            raise HTTPException(status_code=400, detail="One or more fuel_codes are invalid.")

    station = FuelStation(
        name=payload.name.strip(),
        brand=payload.brand.strip() if payload.brand else None,
        address=payload.address.strip() if payload.address else None,
        location=WKTElement(f"POINT({payload.lng} {payload.lat})", srid=4326),
        source=StationSource.COMMUNITY.value,
        verification_status=VerificationStatus.PENDING.value,
        added_by=profile.id,
        is_active=True,
    )
    db.add(station)
    db.flush()

    for ft in fuel_types:
        db.add(
            StationFuel(
                station_id=station.id,
                fuel_type_id=ft.id,
                current_status=FuelAvailabilityStatus.UNKNOWN.value,
                queue_status=QueueStatus.UNKNOWN.value,
            )
        )

    db.commit()
    return StationSubmissionResponse(
        id=str(station.id),
        name=station.name,
        brand=station.brand,
        lat=payload.lat,
        lng=payload.lng,
        verification_status=station.verification_status,
        source=station.source,
    )


@router.post(
    "/{station_id}/confirm",
    response_model=StationConfirmationResponse,
    summary="Confirm or reject a pending station (Auth + GPS proximity required)",
    dependencies=[Depends(write_rate_limit("station_confirm"))],
)
def confirm_pending_station(
    station_id: str,
    payload: StationConfirmCreate,
    profile: Profile = Depends(require_trusted_user(settings.min_trust_for_station_confirm)),
    db: Session = Depends(get_db),
):
    try:
        st_uuid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")

    return submit_station_confirmation(
        db=db,
        station_id=st_uuid,
        profile=profile,
        decision=payload.decision,
        user_lat=payload.user_lat,
        user_lng=payload.user_lng,
        gps_accuracy_meters=payload.gps_accuracy_meters,
    )


@router.post(
    "/{station_id}/reports",
    status_code=201,
    summary="Submit a fuel availability or queue report for a station (Auth required)",
    dependencies=[Depends(write_rate_limit("fuel_report"))],
)
def submit_station_report(
    station_id: str,
    payload: StationReportCreate,
    profile: Profile = Depends(require_trusted_user(settings.min_trust_for_report)),
    db: Session = Depends(get_db),
):
    try:
        st_uuid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")

    return submit_fuel_report_service(
        db=db,
        station_id=st_uuid,
        profile=profile,
        fuel_code=payload.fuel_code,
        availability=payload.availability,
        queue_status=payload.queue_status,
        queue_length=payload.queue_length,
        waiting_minutes=payload.waiting_minutes,
        user_lat=payload.user_lat,
        user_lng=payload.user_lng,
        gps_accuracy_meters=payload.gps_accuracy_meters,
    )


@router.get(
    "/{station_id}/status",
    summary="Get aggregated fuel availability and queue status for a station (Public)",
    dependencies=[Depends(rate_limit_dependency("station_detail", lambda: settings.rate_limit_station_detail_per_min))],
)
def get_station_status(station_id: str, response: Response, db: Session = Depends(get_db)):
    try:
        st_uuid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")
    response.headers["Cache-Control"] = "public, max-age=30"
    return public_cache.get_or_set(
        f"stations:status:{st_uuid}",
        settings.cache_availability_ttl_seconds,
        lambda: get_station_status_service(db, st_uuid),
    )


@router.post(
    "/{station_id}/confirm-report",
    status_code=201,
    summary="Confirm an existing reported fuel status at a station (Auth required)",
    dependencies=[Depends(write_rate_limit("fuel_report"))],
)
def confirm_station_report(
    station_id: str,
    payload: ConfirmReportCreate,
    profile: Profile = Depends(require_trusted_user(settings.min_trust_for_report)),
    db: Session = Depends(get_db),
):
    try:
        st_uuid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")

    return confirm_existing_report_service(
        db=db,
        station_id=st_uuid,
        profile=profile,
        fuel_code=payload.fuel_code,
        user_lat=payload.user_lat,
        user_lng=payload.user_lng,
        gps_accuracy_meters=payload.gps_accuracy_meters,
    )
