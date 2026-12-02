import math
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from app.config import settings
from app.models import (
    FuelAvailabilityStatus,
    FuelReport,
    FuelStation,
    Profile,
    QueueStatus,
    StationFuel,
)


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def validate_report_proximity(
    user_lat: float, user_lng: float, station_lat: float, station_lng: float
) -> float:
    dist = haversine_meters(user_lat, user_lng, station_lat, station_lng)
    if dist > settings.report_max_distance_meters:
        raise HTTPException(
            status_code=403,
            detail=(
                f"You are {round(dist)}m away from this station. "
                f"Must be within {int(settings.report_max_distance_meters)}m to report."
            ),
        )
    return dist


def validate_gps_accuracy(gps_accuracy_meters: float | None, max_accuracy: float | None = None) -> None:
    if gps_accuracy_meters is None:
        return
    limit = max_accuracy if max_accuracy is not None else settings.confirm_max_gps_accuracy_meters
    if gps_accuracy_meters > limit:
        raise HTTPException(
            status_code=422,
            detail=(
                f"GPS accuracy ({round(gps_accuracy_meters)}m) is too low. "
                f"Requires {int(limit)}m or better."
            ),
        )


def enforce_report_rate_limits(
    db: Session, profile_id: uuid.UUID, station_fuel_id: uuid.UUID, now: datetime | None = None
) -> None:
    """Transactional rate limiting: locks profile row, checks daily cap, 60s cooldown, and 15m per-station-fuel cooldown."""
    if now is None:
        now = datetime.now(timezone.utc)

    # Lock profile row for transactional consistency
    db.scalars(select(Profile).where(Profile.id == profile_id).with_for_update()).one()

    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    reports_today = db.scalar(
        select(func.count(FuelReport.id)).where(
            FuelReport.user_id == profile_id,
            FuelReport.created_at >= day_start,
        )
    ) or 0
    if reports_today >= settings.daily_report_limit:
        raise HTTPException(
            status_code=429,
            detail=f"Daily limit of {settings.daily_report_limit} fuel reports reached.",
        )

    latest_at = db.scalar(
        select(func.max(FuelReport.created_at)).where(FuelReport.user_id == profile_id)
    )
    if latest_at is not None:
        if latest_at.tzinfo is None:
            latest_at = latest_at.replace(tzinfo=timezone.utc)
        elapsed = (now - latest_at).total_seconds()
        if elapsed < settings.report_cooldown_seconds:
            raise HTTPException(
                status_code=429,
                detail=f"Cooldown active. Wait {int(settings.report_cooldown_seconds - elapsed)}s.",
            )

    same_cutoff = now - timedelta(minutes=settings.same_station_fuel_cooldown_minutes)
    recent_same = db.scalar(
        select(FuelReport.id)
        .where(
            FuelReport.user_id == profile_id,
            FuelReport.station_fuel_id == station_fuel_id,
            FuelReport.created_at >= same_cutoff,
        )
        .limit(1)
    )
    if recent_same is not None:
        raise HTTPException(
            status_code=429,
            detail=(
                f"You already reported this fuel at this station within the last "
                f"{settings.same_station_fuel_cooldown_minutes} minutes."
            ),
        )


def enforce_station_submit_limit(
    db: Session, profile_id: uuid.UUID, now: datetime | None = None
) -> None:
    if now is None:
        now = datetime.now(timezone.utc)

    db.scalars(select(Profile).where(Profile.id == profile_id).with_for_update()).one()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    submitted_today = db.scalar(
        select(func.count(FuelStation.id)).where(
            FuelStation.added_by == profile_id,
            FuelStation.created_at >= day_start,
        )
    ) or 0
    if submitted_today >= settings.daily_station_submit_limit:
        raise HTTPException(
            status_code=429,
            detail=f"Daily limit of {settings.daily_station_submit_limit} station submissions reached.",
        )


def _weighted_median(samples: list[tuple[int, float]]) -> int | None:
    """Compute weighted median from (value, weight) pairs, returning None if empty."""
    valid = [(val, w) for val, w in samples if w > 0]
    if not valid:
        return None
    valid.sort(key=lambda item: item[0])
    half = sum(w for _, w in valid) / 2.0
    cum = 0.0
    for val, w in valid:
        cum += w
        if cum >= half:
            return int(val)
    return int(valid[-1][0])


def recompute_station_fuel_state(
    db: Session, station_fuel: StationFuel, now: datetime | None = None
) -> StationFuel:
    """Recompute availability & queue independently using freshness * trust weights and 1 latest vote per user per category."""
    if now is None:
        now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=settings.status_expiry_hours)

    reports = db.scalars(
        select(FuelReport)
        .where(
            FuelReport.station_fuel_id == station_fuel.id,
            FuelReport.is_valid.is_(True),
            FuelReport.created_at >= cutoff,
        )
        .order_by(FuelReport.created_at.desc())
    ).all()

    user_ids = list({rep.user_id for rep in reports if rep.user_id is not None})
    active_map: dict[uuid.UUID, bool] = {}
    trust_map: dict[uuid.UUID, float] = {}
    if user_ids:
        rows = db.execute(
            select(Profile.id, Profile.trust_score, Profile.is_banned).where(Profile.id.in_(user_ids))
        ).all()
        for uid_val, score, banned in rows:
            trust_map[uid_val] = max(0.0, float(score))
            active_map[uid_val] = not bool(banned)

    avail_weights = {"available": 0.0, "unavailable": 0.0}
    queue_weights = {"none": 0.0, "short": 0.0, "medium": 0.0, "long": 0.0}
    queue_len_samples: list[tuple[int, float]] = []
    wait_min_samples: list[tuple[int, float]] = []

    seen_avail_users: set[uuid.UUID] = set()
    seen_q_status_users: set[uuid.UUID] = set()
    seen_q_len_users: set[uuid.UUID] = set()
    seen_wait_users: set[uuid.UUID] = set()

    newest_avail_at: datetime | None = None
    newest_queue_at: datetime | None = None

    for rep in reports:
        if rep.user_id in active_map and not active_map[rep.user_id]:
            continue
        ts = rep.created_at
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        age_min = max(0.0, (now - ts).total_seconds() / 60.0)
        freshness = 1.0 if age_min < 30 else 0.6 if age_min < 90 else 0.3 if age_min < 240 else 0.0
        if freshness == 0.0:
            continue

        # Prefer stable historical trust_score_at_submission when present
        sub_trust = getattr(rep, "trust_score_at_submission", None)
        trust = (
            float(sub_trust)
            if sub_trust is not None
            else trust_map.get(
                rep.user_id,
                float(rep.user.trust_score)
                if getattr(rep, "user", None) is not None
                else settings.initial_trust_score,
            )
        )
        w = freshness * max(0.0, trust)
        if w <= 0.0:
            continue

        if rep.availability in avail_weights and rep.user_id not in seen_avail_users:
            seen_avail_users.add(rep.user_id)
            avail_weights[rep.availability] += w
            if newest_avail_at is None or ts > newest_avail_at:
                newest_avail_at = ts

        if rep.queue_status in queue_weights and rep.user_id not in seen_q_status_users:
            seen_q_status_users.add(rep.user_id)
            queue_weights[rep.queue_status] += w
            if newest_queue_at is None or ts > newest_queue_at:
                newest_queue_at = ts

        if rep.queue_length is not None and rep.user_id not in seen_q_len_users:
            seen_q_len_users.add(rep.user_id)
            queue_len_samples.append((rep.queue_length, w))
            if newest_queue_at is None or ts > newest_queue_at:
                newest_queue_at = ts

        if rep.waiting_minutes is not None and rep.user_id not in seen_wait_users:
            seen_wait_users.add(rep.user_id)
            wait_min_samples.append((rep.waiting_minutes, w))
            if newest_queue_at is None or ts > newest_queue_at:
                newest_queue_at = ts

    avail_total = sum(avail_weights.values())
    if avail_total > 0:
        if abs(avail_weights["available"] - avail_weights["unavailable"]) < 1e-9:
            station_fuel.current_status = FuelAvailabilityStatus.UNKNOWN.value
            station_fuel.confidence_score = 0.5
            station_fuel.has_conflicting_reports = True
        else:
            top_avail = (
                "available"
                if avail_weights["available"] > avail_weights["unavailable"]
                else "unavailable"
            )
            ratio = avail_weights[top_avail] / avail_total
            station_fuel.current_status = top_avail
            station_fuel.confidence_score = round(ratio, 3)
            station_fuel.has_conflicting_reports = ratio <= 0.6
        station_fuel.last_reported_at = newest_avail_at
    else:
        station_fuel.current_status = FuelAvailabilityStatus.UNKNOWN.value
        station_fuel.confidence_score = None
        station_fuel.has_conflicting_reports = False
        station_fuel.last_reported_at = None

    queue_total = sum(queue_weights.values())
    if queue_total > 0 or queue_len_samples or wait_min_samples:
        station_fuel.queue_status = (
            max(queue_weights, key=lambda k: queue_weights[k])
            if queue_total > 0
            else QueueStatus.UNKNOWN.value
        )
        station_fuel.queue_length = _weighted_median(queue_len_samples)
        station_fuel.waiting_minutes = _weighted_median(wait_min_samples)
        station_fuel.queue_updated_at = newest_queue_at
    else:
        station_fuel.queue_status = QueueStatus.UNKNOWN.value
        station_fuel.queue_length = None
        station_fuel.waiting_minutes = None
        station_fuel.queue_updated_at = None

    station_fuel.updated_at = now
    return station_fuel


def cleanup_old_fuel_reports(db: Session, retention_days: int | None = None) -> int:
    days = retention_days if retention_days is not None else settings.report_retention_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    result = db.execute(delete(FuelReport).where(FuelReport.created_at < cutoff))
    return int(result.rowcount or 0)

