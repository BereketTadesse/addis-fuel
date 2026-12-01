import uuid
from fastapi import APIRouter, Depends, HTTPException
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.dependencies.auth import require_trusted_user
from app.models import FuelReport, FuelStation, FuelType, Profile, StationFuel, VerificationStatus
from app.schemas import FuelReportCreate
from app.services.protection import (
    enforce_report_rate_limits,
    recompute_station_fuel_state,
    require_trust,
    validate_report_proximity,
)

router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.post(
    "",
    status_code=201,
    summary="Submit a fuel availability or queue report (Auth required)",
    description="Requires registered non-banned user, trust check, 500m GPS proximity, 10/day cap, 60s cooldown, and 15m per-station-fuel cooldown.",
)
def submit_fuel_report(
    payload: FuelReportCreate,
    profile: Profile = Depends(require_trusted_user(settings.min_trust_for_report)),
    db: Session = Depends(get_db),
):

    try:
        st_uuid = uuid.UUID(payload.station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station_id.")

    geom = cast(FuelStation.location, Geometry)
    row = db.execute(
        select(
            FuelStation,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lng"),
        ).where(
            FuelStation.id == st_uuid,
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
        )
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Verified active station not found.")

    station, st_lat, st_lng = row
    validate_report_proximity(payload.user_lat, payload.user_lng, st_lat, st_lng)

    fuel_type = db.scalars(
        select(FuelType).where(FuelType.code == payload.fuel_code, FuelType.is_active.is_(True))
    ).first()
    if not fuel_type:
        raise HTTPException(status_code=400, detail=f"Unknown fuel_code '{payload.fuel_code}'.")

    station_fuel = db.scalars(
        select(StationFuel).where(
            StationFuel.station_id == station.id,
            StationFuel.fuel_type_id == fuel_type.id,
        )
    ).first()
    if station_fuel is None:
        station_fuel = StationFuel(station_id=station.id, fuel_type_id=fuel_type.id)
        db.add(station_fuel)
        db.flush()

    enforce_report_rate_limits(db, profile.id, station_fuel.id)

    report = FuelReport(
        station_fuel_id=station_fuel.id,
        user_id=profile.id,
        availability=payload.availability,
        queue_status=payload.queue_status,
        queue_length=payload.queue_length,
        waiting_minutes=payload.waiting_minutes,
        is_valid=True,
    )
    db.add(report)
    db.flush()

    recompute_station_fuel_state(db, station_fuel)
    db.commit()
    db.refresh(report)

    return {
        "report_id": str(report.id),
        "station_id": str(station.id),
        "fuel_code": fuel_type.code,
        "current_status": station_fuel.current_status,
        "queue_status": station_fuel.queue_status,
        "has_conflicting_reports": station_fuel.has_conflicting_reports,
        "created_at": report.created_at,
    }
