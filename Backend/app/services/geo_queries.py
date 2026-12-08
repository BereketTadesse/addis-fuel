import uuid
from geoalchemy2 import Geography, Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session, selectinload
from app.models import FuelStation, StationFuel, VerificationStatus

MAX_RADIUS_METERS = 25000.0
MAX_LIMIT = 200


def geog_point(lat: float, lng: float):
    """A WGS84 geography point built from bound parameters (no SQL string formatting)."""
    return cast(
        func.ST_SetSRID(func.ST_MakePoint(float(lng), float(lat)), 4326),
        Geography(geometry_type="POINT", srid=4326),
    )


def _coord_exprs():
    geom = cast(FuelStation.location, Geometry)
    return (
        func.ST_Y(geom).label("lat"),
        func.ST_X(geom).label("lng"),
    )


def query_stations_paginated(
    db: Session,
    limit: int = 100,
    offset: int = 0,
    bbox: tuple[float, float, float, float] | None = None,
) -> tuple[list[tuple[FuelStation, float, float]], int]:
    """Return active, verified stations with optional map bounding box filter."""
    safe_limit = min(max(1, limit), MAX_LIMIT)
    safe_offset = max(0, offset)

    filters = [
        FuelStation.is_active.is_(True),
        FuelStation.verification_status == VerificationStatus.VERIFIED.value,
    ]
    if bbox is not None:
        min_lat, min_lng, max_lat, max_lng = bbox
        envelope = func.ST_MakeEnvelope(min_lng, min_lat, max_lng, max_lat, 4326)
        filters.append(func.ST_Intersects(cast(FuelStation.location, Geometry), envelope))

    total = db.scalar(select(func.count(FuelStation.id)).where(*filters)) or 0

    lat_expr, lng_expr = _coord_exprs()
    rows = db.execute(
        select(FuelStation, lat_expr, lng_expr)
        .options(selectinload(FuelStation.station_fuels).selectinload(StationFuel.fuel_type))
        .where(*filters)
        .order_by(FuelStation.name.asc().nulls_last(), FuelStation.id.asc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    return [(st, float(lat), float(lng)) for st, lat, lng in rows], int(total)


def query_nearby_stations(
    db: Session,
    lat: float,
    lng: float,
    radius_meters: float = 5000.0,
    limit: int = 50,
    offset: int = 0,
) -> list[tuple[FuelStation, float, float, float]]:
    """Return active, verified stations within radius_meters sorted by PostGIS ST_Distance."""
    safe_radius = min(max(100.0, radius_meters), MAX_RADIUS_METERS)
    safe_limit = min(max(1, limit), MAX_LIMIT)
    safe_offset = max(0, offset)

    user_point = geog_point(lat, lng)
    dist_expr = func.ST_Distance(FuelStation.location, user_point).label("distance_meters")
    lat_expr, lng_expr = _coord_exprs()

    rows = db.execute(
        select(FuelStation, lat_expr, lng_expr, dist_expr)
        .options(selectinload(FuelStation.station_fuels).selectinload(StationFuel.fuel_type))
        .where(
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
            func.ST_DWithin(FuelStation.location, user_point, safe_radius),
        )
        .order_by(dist_expr.asc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    return [(st, float(st_lat), float(st_lng), float(dist)) for st, st_lat, st_lng, dist in rows]


def query_station_by_id(
    db: Session, station_id: uuid.UUID
) -> tuple[FuelStation, float, float] | None:
    lat_expr, lng_expr = _coord_exprs()
    row = db.execute(
        select(FuelStation, lat_expr, lng_expr)
        .options(selectinload(FuelStation.station_fuels).selectinload(StationFuel.fuel_type))
        .where(
            FuelStation.id == station_id,
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
        )
    ).first()
    if not row:
        return None
    st, lat, lng = row
    return st, float(lat), float(lng)


def find_nearby_duplicate_stations(
    db: Session,
    lat: float,
    lng: float,
    radius_meters: float = 50.0,
    limit: int = 5,
) -> list[tuple[FuelStation, float]]:
    """Find active stations (verified, pending, or under_review) within radius_meters."""
    point = geog_point(lat, lng)
    dist_expr = func.ST_Distance(FuelStation.location, point).label("distance_meters")

    rows = db.execute(
        select(FuelStation, dist_expr)
        .where(
            FuelStation.is_active.is_(True),
            func.ST_DWithin(FuelStation.location, point, radius_meters),
        )
        .order_by(dist_expr.asc())
        .limit(limit)
    ).all()

    return [(st, float(dist)) for st, dist in rows]

