import uuid
from datetime import datetime, timezone
from fastapi import HTTPException
from geoalchemy2 import Geometry
from sqlalchemy import case, cast, func, select
from sqlalchemy.orm import Session
from app.config import settings
from app.models import (
    ConfirmationDecision,
    FuelStation,
    Profile,
    StationConfirmation,
    VerificationMethod,
    VerificationStatus,
)


def get_nearby_pending_stations(
    db: Session,
    lat: float,
    lng: float,
    radius_meters: float = 5000.0,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    """Return active pending stations within radius_meters sorted by PostGIS distance."""
    safe_radius = min(max(100.0, radius_meters), 25000.0)
    safe_limit = min(max(1, limit), 200)
    safe_offset = max(0, offset)

    user_point = func.ST_GeogFromText(f"SRID=4326;POINT({lng} {lat})")
    dist_expr = func.ST_Distance(FuelStation.location, user_point).label("distance_meters")
    geom = cast(FuelStation.location, Geometry)

    confirm_sum = func.coalesce(
        func.sum(
            case((StationConfirmation.decision == ConfirmationDecision.CONFIRM.value, 1), else_=0)
        ),
        0,
    ).label("confirmations")
    reject_sum = func.coalesce(
        func.sum(
            case((StationConfirmation.decision == ConfirmationDecision.REJECT.value, 1), else_=0)
        ),
        0,
    ).label("rejections")

    rows = db.execute(
        select(
            FuelStation,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lng"),
            dist_expr,
            confirm_sum,
            reject_sum,
        )
        .outerjoin(StationConfirmation, StationConfirmation.station_id == FuelStation.id)
        .where(
            FuelStation.is_active.is_(True),
            FuelStation.verification_status.in_(
                [VerificationStatus.PENDING.value, VerificationStatus.UNDER_REVIEW.value]
            ),
            func.ST_DWithin(FuelStation.location, user_point, safe_radius),
        )
        .group_by(FuelStation.id)
        .order_by(dist_expr.asc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    return [
        {
            "id": str(st.id),
            "name": st.name,
            "brand": st.brand,
            "address": st.address,
            "lat": float(st_lat),
            "lng": float(st_lng),
            "added_by": str(st.added_by) if st.added_by else None,
            "verification_status": st.verification_status,
            "distance_meters": round(float(dist), 1),
            "confirmations": int(confirms),
            "rejections": int(rejects),
            "created_at": st.created_at,
        }
        for st, st_lat, st_lng, dist, confirms, rejects in rows
    ]


def submit_station_confirmation(
    db: Session,
    station_id: uuid.UUID,
    profile: Profile,
    decision: str,
    user_lat: float,
    user_lng: float,
    gps_accuracy_meters: float,
) -> dict:
    """Transactionally validate GPS accuracy & PostGIS distance, record vote, and update verification state."""
    if gps_accuracy_meters > settings.confirm_max_gps_accuracy_meters:
        raise HTTPException(
            status_code=422,
            detail=(
                f"GPS accuracy ({round(gps_accuracy_meters)}m) is too low. "
                f"Requires {int(settings.confirm_max_gps_accuracy_meters)}m or better."
            ),
        )

    user_point = func.ST_GeogFromText(f"SRID=4326;POINT({user_lng} {user_lat})")
    dist_expr = func.ST_Distance(FuelStation.location, user_point).label("distance_meters")

    row = db.execute(
        select(FuelStation, dist_expr)
        .where(FuelStation.id == station_id, FuelStation.is_active.is_(True))
        .with_for_update()
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Station not found.")

    station, distance_meters = row
    dist_m = float(distance_meters)

    if station.added_by == profile.id:
        raise HTTPException(
            status_code=403, detail="Station creators cannot confirm their own submission."
        )

    existing_vote = db.scalars(
        select(StationConfirmation).where(
            StationConfirmation.station_id == station.id,
            StationConfirmation.user_id == profile.id,
        )
    ).first()
    if existing_vote is not None:
        raise HTTPException(status_code=409, detail="You have already voted on this station.")

    if dist_m > settings.confirm_max_distance_meters:
        raise HTTPException(
            status_code=403,
            detail=(
                f"You are {round(dist_m)}m away from this station. "
                f"Must be within {int(settings.confirm_max_distance_meters)}m to verify."
            ),
        )

    # Store only calculated distance and accuracy (never permanent user GPS coords)
    db.add(
        StationConfirmation(
            station_id=station.id,
            user_id=profile.id,
            decision=decision,
            distance_meters=round(dist_m, 2),
            gps_accuracy_meters=round(gps_accuracy_meters, 2),
        )
    )
    db.flush()

    confirms = db.scalar(
        select(func.count(StationConfirmation.id)).where(
            StationConfirmation.station_id == station.id,
            StationConfirmation.decision == ConfirmationDecision.CONFIRM.value,
        )
    ) or 0
    rejects = db.scalar(
        select(func.count(StationConfirmation.id)).where(
            StationConfirmation.station_id == station.id,
            StationConfirmation.decision == ConfirmationDecision.REJECT.value,
        )
    ) or 0

    now = datetime.now(timezone.utc)
    if station.verification_status in (
        VerificationStatus.PENDING.value,
        VerificationStatus.UNDER_REVIEW.value,
    ):
        if rejects > 0:
            station.verification_status = VerificationStatus.UNDER_REVIEW.value
        elif confirms >= 3:
            station.verification_status = VerificationStatus.VERIFIED.value
            station.verification_method = VerificationMethod.COMMUNITY.value
            station.verified_by = profile.id
            station.verified_at = now

    db.commit()
    return {
        "station_id": str(station.id),
        "verification_status": station.verification_status,
        "confirmations": int(confirms),
        "rejections": int(rejects),
        "distance_meters": round(dist_m, 2),
    }

