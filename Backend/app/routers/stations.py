from datetime import datetime, timedelta, timezone
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from geoalchemy2.elements import WKTElement
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.dependencies.auth import require_registered_user, require_trusted_user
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
from app.schemas import StationConfirmCreate
from app.services.geo_queries import (
    MAX_LIMIT,
    MAX_RADIUS_METERS,
    find_nearby_duplicate_stations,
    query_nearby_stations,
    query_station_by_id,
    query_stations_paginated,
)
from app.services.protection import enforce_station_submit_limit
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
)
def list_stations(
    limit: int = Query(default=100, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    bbox: str | None = Query(default=None, description="Optional 'min_lat,min_lng,max_lat,max_lng'"),
    db: Session = Depends(get_db),
):
    parsed_bbox = _parse_bbox(bbox)
    rows, total = query_stations_paginated(db, limit=limit, offset=offset, bbox=parsed_bbox)
    now = datetime.now(timezone.utc)
    return PaginatedStationsResponse(
        items=[_to_station_response(st, lat, lng, now) for st, lat, lng in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/nearby",
    response_model=list[StationResponse],
    summary="Find nearby verified fuel stations sorted by distance (Public)",
)
def nearby_stations(
    lat: float = Query(..., ge=-90, le=90),
    lng: float = Query(..., ge=-180, le=180),
    radius_meters: float = Query(default=5000.0, ge=100.0, le=MAX_RADIUS_METERS),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    rows = query_nearby_stations(
        db, lat=lat, lng=lng, radius_meters=radius_meters, limit=limit, offset=offset
    )
    now = datetime.now(timezone.utc)
    return [_to_station_response(st, st_lat, st_lng, now, dist) for st, st_lat, st_lng, dist in rows]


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
)
def get_station(station_id: str, db: Session = Depends(get_db)):
    try:
        st_uuid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")

    result = query_station_by_id(db, st_uuid)
    if result is None:
        raise HTTPException(status_code=404, detail="Station not found.")

    st, lat, lng = result
    return _to_station_response(st, lat, lng, datetime.now(timezone.utc))


@router.post(
    "",
    response_model=StationSubmissionResponse,
    status_code=201,
    summary="Submit a missing fuel station (Auth required)",
)
def submit_station(
    payload: StationCreateDTO,
    profile: Profile = Depends(require_registered_user),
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
