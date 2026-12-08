import logging
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload
from app.config import settings
from app.models import (
    FuelAvailabilityStatus,
    FuelReport,
    FuelStation,
    FuelType,
    Profile,
    QueueStatus,
    ReportValidationStatus,
    StationFuel,
    TrustEventReason,
    TrustReferenceType,
    VerificationStatus,
)
from app.services.audit_service import record_audit_log
from app.services.cache_service import invalidate_station_caches
from app.services.protection import (
    enforce_report_rate_limits,
    recompute_station_fuel_state,
    validate_gps_accuracy,
    validate_report_proximity,
)
from app.services.report_validation_service import evaluate_recent_reports_for_station_fuel
from app.services.reputation_service import apply_trust_adjustment

logger = logging.getLogger("addis_fuel.reporting")


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def serialize_station_fuel(sf: StationFuel, now: datetime | None = None) -> dict:
    """Serialize StationFuel while enforcing the 4-hour expiration rule on read."""
    if now is None:
        now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=settings.status_expiry_hours)

    last_rep = _as_utc(sf.last_reported_at)
    queue_upd = _as_utc(sf.queue_updated_at)

    avail_expired = last_rep is None or last_rep < cutoff
    queue_expired = queue_upd is None or queue_upd < cutoff

    current_status = (
        FuelAvailabilityStatus.UNKNOWN.value if avail_expired else sf.current_status
    )
    confidence_score = None if avail_expired else sf.confidence_score
    has_conflict = False if avail_expired else bool(sf.has_conflicting_reports)

    queue_status = QueueStatus.UNKNOWN.value if queue_expired else sf.queue_status
    queue_length = None if queue_expired else sf.queue_length
    waiting_minutes = None if queue_expired else sf.waiting_minutes

    return {
        "station_fuel_id": str(sf.id),
        "fuel_code": sf.fuel_type.code if sf.fuel_type else "",
        "fuel_name": sf.fuel_type.name if sf.fuel_type else "",
        "availability": current_status,
        "queue_status": queue_status,
        "queue_length": queue_length,
        "waiting_minutes": waiting_minutes,
        "confidence_score": confidence_score,
        "has_conflicting_reports": has_conflict,
        "last_reported_at": None if avail_expired else last_rep,
        "queue_updated_at": None if queue_expired else queue_upd,
        "is_community_estimate": True,
    }


def _load_verified_station_coords(db: Session, station_id: uuid.UUID) -> tuple[FuelStation, float, float]:
    geom = cast(FuelStation.location, Geometry)
    row = db.execute(
        select(
            FuelStation,
            func.ST_Y(geom).label("lat"),
            func.ST_X(geom).label("lng"),
        ).where(
            FuelStation.id == station_id,
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
        )
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Verified active station not found.")
    station, st_lat, st_lng = row
    return station, float(st_lat), float(st_lng)


def submit_fuel_report_service(
    db: Session,
    *,
    station_id: uuid.UUID,
    profile: Profile,
    fuel_code: str,
    availability: str | None,
    queue_status: str | None,
    queue_length: int | None,
    waiting_minutes: int | None,
    user_lat: float,
    user_lng: float,
    gps_accuracy_meters: float | None = None,
    is_confirmation: bool = False,
    now: datetime | None = None,
) -> dict:
    """Transactionally validate, enforce idempotency & rate limits, insert report, and recompute state."""
    if now is None:
        now = datetime.now(timezone.utc)

    validate_gps_accuracy(gps_accuracy_meters, max_accuracy=settings.report_max_gps_accuracy_meters)

    station, st_lat, st_lng = _load_verified_station_coords(db, station_id)
    validate_report_proximity(user_lat, user_lng, st_lat, st_lng)

    fuel_type = db.scalars(
        select(FuelType).where(FuelType.code == fuel_code, FuelType.is_active.is_(True))
    ).first()
    if not fuel_type:
        raise HTTPException(status_code=400, detail=f"Unknown fuel_code '{fuel_code}'.")

    # Create the row if missing without racing a concurrent first report (unique station+fuel),
    # then lock it. Lock order everywhere is station_fuel -> profiles, to avoid deadlocks.
    db.execute(
        pg_insert(StationFuel)
        .values(
            id=uuid.uuid4(),
            station_id=station.id,
            fuel_type_id=fuel_type.id,
            current_status=FuelAvailabilityStatus.UNKNOWN.value,
            queue_status=QueueStatus.UNKNOWN.value,
        )
        .on_conflict_do_nothing(index_elements=["station_id", "fuel_type_id"])
    )
    station_fuel = db.scalars(
        select(StationFuel)
        .where(
            StationFuel.station_id == station.id,
            StationFuel.fuel_type_id == fuel_type.id,
        )
        .with_for_update()
    ).one()

    # Idempotency check for retried identical submissions within the retry window
    retry_cutoff = now - timedelta(seconds=settings.report_idempotency_window_seconds)
    recent_identical = db.scalars(
        select(FuelReport)
        .where(
            FuelReport.station_fuel_id == station_fuel.id,
            FuelReport.user_id == profile.id,
            FuelReport.is_valid.is_(True),
            FuelReport.created_at >= retry_cutoff,
            FuelReport.availability == availability,
            FuelReport.queue_status == queue_status,
            FuelReport.queue_length == queue_length,
            FuelReport.waiting_minutes == waiting_minutes,
        )
        .order_by(FuelReport.created_at.desc())
        .limit(1)
    ).first()
    if recent_identical is not None:
        return {
            "report_id": str(recent_identical.id),
            "station_id": str(station.id),
            "fuel_code": fuel_type.code,
            "current_status": station_fuel.current_status,
            "queue_status": station_fuel.queue_status,
            "queue_length": station_fuel.queue_length,
            "waiting_minutes": station_fuel.waiting_minutes,
            "confidence_score": station_fuel.confidence_score,
            "has_conflicting_reports": station_fuel.has_conflicting_reports,
            "last_reported_at": station_fuel.last_reported_at,
            "queue_updated_at": station_fuel.queue_updated_at,
            "created_at": recent_identical.created_at,
            "idempotent_replay": True,
        }

    enforce_report_rate_limits(db, profile.id, station_fuel.id, now=now)

    report = FuelReport(
        station_fuel_id=station_fuel.id,
        user_id=profile.id,
        availability=availability,
        queue_status=queue_status,
        queue_length=queue_length,
        waiting_minutes=waiting_minutes,
        is_valid=True,
        trust_score_at_submission=float(profile.trust_score),
        is_confirmation=is_confirmation,
    )
    if is_confirmation:
        # Confirmations are never rewarded themselves, so they are settled immediately
        report.validation_status = ReportValidationStatus.INCONCLUSIVE.value
        report.queue_validation_status = ReportValidationStatus.INCONCLUSIVE.value
        report.evaluated_at = now
    db.add(report)
    profile.total_reports = max(0, int(getattr(profile, "total_reports", 0) or 0)) + 1
    profile.last_active_at = now
    db.flush()

    recompute_station_fuel_state(db, station_fuel, now=now)
    # Commit the report first: this releases the submitter's profile lock before rewards lock
    # other profiles, so concurrent submissions cannot deadlock on each other's profiles.
    db.commit()
    invalidate_station_caches(str(station.id))

    try:
        evaluate_recent_reports_for_station_fuel(db, station_fuel.id, now=now)
        db.commit()
    except Exception:
        # The report is already saved; the scheduled evaluation job will retry the rewards.
        db.rollback()
        logger.exception("Reputation evaluation failed for station_fuel %s", station_fuel.id)

    db.refresh(report)

    return {
        "report_id": str(report.id),
        "station_id": str(station.id),
        "fuel_code": fuel_type.code,
        "current_status": station_fuel.current_status,
        "queue_status": station_fuel.queue_status,
        "queue_length": station_fuel.queue_length,
        "waiting_minutes": station_fuel.waiting_minutes,
        "confidence_score": station_fuel.confidence_score,
        "has_conflicting_reports": station_fuel.has_conflicting_reports,
        "last_reported_at": station_fuel.last_reported_at,
        "queue_updated_at": station_fuel.queue_updated_at,
        "created_at": report.created_at,
        "idempotent_replay": False,
    }


def confirm_existing_report_service(
    db: Session,
    *,
    station_id: uuid.UUID,
    profile: Profile,
    fuel_code: str,
    user_lat: float,
    user_lng: float,
    gps_accuracy_meters: float | None = None,
    now: datetime | None = None,
) -> dict:
    """Confirm an existing non-expired station status using the same reporting pipeline."""
    if now is None:
        now = datetime.now(timezone.utc)

    fuel_type = db.scalars(
        select(FuelType).where(FuelType.code == fuel_code, FuelType.is_active.is_(True))
    ).first()
    if not fuel_type:
        raise HTTPException(status_code=400, detail=f"Unknown fuel_code '{fuel_code}'.")

    station_fuel = db.scalars(
        select(StationFuel).where(
            StationFuel.station_id == station_id,
            StationFuel.fuel_type_id == fuel_type.id,
        )
    ).first()
    if station_fuel is None:
        raise HTTPException(status_code=404, detail="No active report to confirm for this fuel.")

    view = serialize_station_fuel(station_fuel, now=now)
    avail = view["availability"] if view["availability"] in ("available", "unavailable") else None
    q_status = (
        view["queue_status"]
        if view["queue_status"] in ("none", "short", "medium", "long")
        else None
    )
    if avail is None and q_status is None:
        raise HTTPException(status_code=404, detail="Current status has expired or is unknown.")

    return submit_fuel_report_service(
        db,
        station_id=station_id,
        profile=profile,
        fuel_code=fuel_code,
        availability=avail,
        queue_status=q_status,
        queue_length=None,
        waiting_minutes=None,
        user_lat=user_lat,
        user_lng=user_lng,
        gps_accuracy_meters=gps_accuracy_meters,
        is_confirmation=True,
        now=now,
    )


def get_station_status_service(db: Session, station_id: uuid.UUID) -> dict:
    station = db.scalars(
        select(FuelStation)
        .options(selectinload(FuelStation.station_fuels).selectinload(StationFuel.fuel_type))
        .where(
            FuelStation.id == station_id,
            FuelStation.is_active.is_(True),
            FuelStation.verification_status == VerificationStatus.VERIFIED.value,
        )
    ).first()
    if not station:
        raise HTTPException(status_code=404, detail="Verified active station not found.")

    now = datetime.now(timezone.utc)
    return {
        "station_id": str(station.id),
        "name": station.name,
        "brand": station.brand,
        "fuels": [serialize_station_fuel(sf, now=now) for sf in station.station_fuels],
    }


def list_user_reports_service(
    db: Session, user_id: uuid.UUID, limit: int = 20, offset: int = 0
) -> tuple[list[dict], int]:
    safe_limit = min(max(1, limit), 100)
    safe_offset = max(0, offset)

    total = db.scalar(select(func.count(FuelReport.id)).where(FuelReport.user_id == user_id)) or 0
    rows = db.scalars(
        select(FuelReport)
        .options(
            selectinload(FuelReport.station_fuel).selectinload(StationFuel.station),
            selectinload(FuelReport.station_fuel).selectinload(StationFuel.fuel_type),
        )
        .where(FuelReport.user_id == user_id)
        .order_by(FuelReport.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    items = [
        {
            "id": str(r.id),
            "station_id": str(r.station_fuel.station_id) if r.station_fuel else "",
            "station_name": (
                r.station_fuel.station.name
                if r.station_fuel and r.station_fuel.station
                else None
            ),
            "fuel_code": (
                r.station_fuel.fuel_type.code
                if r.station_fuel and r.station_fuel.fuel_type
                else ""
            ),
            "availability": r.availability,
            "queue_status": r.queue_status,
            "queue_length": r.queue_length,
            "waiting_minutes": r.waiting_minutes,
            "is_valid": r.is_valid,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return items, int(total)


def list_admin_reports_service(
    db: Session,
    *,
    limit: int = 50,
    offset: int = 0,
    valid_only: bool = False,
    station_id: uuid.UUID | None = None,
    fuel_code: str | None = None,
    user_id: uuid.UUID | None = None,
    availability: str | None = None,
    queue_status: str | None = None,
    validation_status: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    suspicious_only: bool = False,
) -> tuple[list[dict], int]:
    safe_limit = min(max(1, limit), 100)
    safe_offset = max(0, offset)
    filters = []
    if valid_only:
        filters.append(FuelReport.is_valid.is_(True))
    if user_id is not None:
        filters.append(FuelReport.user_id == user_id)
    if availability:
        filters.append(FuelReport.availability == availability)
    if queue_status:
        filters.append(FuelReport.queue_status == queue_status)
    if validation_status:
        filters.append(FuelReport.validation_status == validation_status)
    if date_from is not None:
        filters.append(FuelReport.created_at >= date_from)
    if date_to is not None:
        filters.append(FuelReport.created_at <= date_to)
    if station_id is not None:
        filters.append(
            FuelReport.station_fuel_id.in_(
                select(StationFuel.id).where(StationFuel.station_id == station_id)
            )
        )
    if fuel_code:
        filters.append(
            FuelReport.station_fuel_id.in_(
                select(StationFuel.id)
                .join(FuelType, FuelType.id == StationFuel.fuel_type_id)
                .where(FuelType.code == fuel_code)
            )
        )
    if suspicious_only:
        filters.append(
            FuelReport.station_fuel_id.in_(
                select(StationFuel.id).where(StationFuel.has_conflicting_reports.is_(True))
            )
        )

    total = db.scalar(select(func.count(FuelReport.id)).where(*filters)) or 0
    rows = db.scalars(
        select(FuelReport)
        .options(
            selectinload(FuelReport.user),
            selectinload(FuelReport.station_fuel).selectinload(StationFuel.station),
            selectinload(FuelReport.station_fuel).selectinload(StationFuel.fuel_type),
        )
        .where(*filters)
        .order_by(FuelReport.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()

    items = [
        {
            "id": str(r.id),
            "user_id": str(r.user_id) if r.user_id else None,
            "user_display_name": r.user.display_name if r.user else None,
            "user_trust_score": r.user.trust_score if r.user else None,
            "station_id": str(r.station_fuel.station_id) if r.station_fuel else "",
            "station_name": (
                r.station_fuel.station.name
                if r.station_fuel and r.station_fuel.station
                else None
            ),
            "fuel_code": (
                r.station_fuel.fuel_type.code
                if r.station_fuel and r.station_fuel.fuel_type
                else ""
            ),
            "availability": r.availability,
            "queue_status": r.queue_status,
            "queue_length": r.queue_length,
            "waiting_minutes": r.waiting_minutes,
            "validation_status": r.validation_status,
            "is_valid": r.is_valid,
            "created_at": r.created_at,
        }
        for r in rows
    ]
    return items, int(total)


def invalidate_report_service(
    db: Session,
    report_id: uuid.UUID,
    *,
    admin_profile: Profile | None = None,
    apply_penalty: bool = False,
    reason_note: str | None = None,
) -> dict:
    report = db.get(FuelReport, report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    # Lock station_fuel before any profile (the penalty locks the author's profile): the same
    # order as report submission, so the two paths cannot deadlock.
    db.execute(
        select(StationFuel.id).where(StationFuel.id == report.station_fuel_id).with_for_update()
    )
    now = datetime.now(timezone.utc)
    was_valid = bool(report.is_valid)
    report.is_valid = False
    report.validation_status = ReportValidationStatus.INVALIDATED.value
    report.queue_validation_status = ReportValidationStatus.INVALIDATED.value
    report.evaluated_at = now

    if was_valid and report.user_id is not None:
        author = db.get(Profile, report.user_id)
        if author is not None:
            author.invalidated_reports = max(0, int(author.invalidated_reports)) + 1

    # A report whose author was deleted has nobody left to penalise
    penalty_applied = apply_penalty and report.user_id is not None
    if penalty_applied:
        apply_trust_adjustment(
            db,
            user_id=report.user_id,
            raw_delta=settings.trust_penalty_false_report,
            reason=TrustEventReason.FALSE_REPORT.value,
            reference_type=TrustReferenceType.FUEL_REPORT.value,
            reference_id=report.id,
            event_key=f"false_report:{report.id}",
            evidence={"note": reason_note or "Admin invalidated false report"},
            performed_by=admin_profile.id if admin_profile else None,
            bypass_daily_cap=True,
            now=now,
        )

    db.flush()
    recompute_station_fuel_state(db, report.station_fuel, now=now)
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="report_invalidated",
        entity_type="fuel_report",
        entity_id=report.id,
        previous_values={"is_valid": was_valid},
        new_values={"is_valid": False, "penalty_applied": penalty_applied},
        reason=reason_note or "Admin invalidated report",
    )
    db.commit()
    invalidate_station_caches(str(report.station_fuel.station_id))
    return {
        "status": "invalidated",
        "report_id": str(report.id),
        "station_id": str(report.station_fuel.station_id),
        "current_status": report.station_fuel.current_status,
        "queue_status": report.station_fuel.queue_status,
        "penalty_applied": penalty_applied,
    }

