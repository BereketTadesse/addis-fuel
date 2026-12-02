import uuid
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.models import (
    FuelReport,
    Profile,
    ReportValidationStatus,
    StationFuel,
    TrustEventReason,
    TrustReferenceType,
)
from app.services.reputation_service import apply_trust_adjustment


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _queue_matches(a: FuelReport, b: FuelReport) -> bool:
    if a.queue_status is not None and b.queue_status is not None and a.queue_status == b.queue_status:
        return True
    if (
        a.queue_length is not None
        and b.queue_length is not None
        and abs(a.queue_length - b.queue_length) <= settings.queue_length_tolerance
    ):
        return True
    if (
        a.waiting_minutes is not None
        and b.waiting_minutes is not None
        and abs(a.waiting_minutes - b.waiting_minutes) <= settings.queue_wait_minutes_tolerance
    ):
        return True
    return False


def evaluate_recent_reports_for_station_fuel(
    db: Session, station_fuel_id: uuid.UUID, now: datetime | None = None
) -> dict[str, int]:
    """
    Evaluate pending fuel & queue observations for one station_fuel using independent
    corroboration from >=2 other distinct non-banned users within corroboration_window_minutes.

    Concurrency: the station_fuel row is locked first so evaluations of the same station_fuel are
    serialized, and rewarded profiles are then locked in ascending user_id order so concurrent
    evaluations of different station_fuels can never deadlock on each other's profile locks.
    Callers must not already hold other profile locks in the same transaction.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    db.execute(select(StationFuel.id).where(StationFuel.id == station_fuel_id).with_for_update())

    expiry_cutoff = now - timedelta(hours=settings.status_expiry_hours)
    recent_reports = list(
        db.scalars(
            select(FuelReport)
            .join(Profile, Profile.id == FuelReport.user_id)
            .where(
                FuelReport.station_fuel_id == station_fuel_id,
                FuelReport.is_valid.is_(True),
                FuelReport.created_at >= expiry_cutoff,
                Profile.is_banned.is_(False),
            )
            .order_by(FuelReport.created_at.asc())
        ).all()
    )

    window = timedelta(minutes=settings.corroboration_window_minutes)
    min_others = settings.corroboration_min_other_users

    # Phase 1: decide which observations are corroborated (no locks taken yet).
    # Each award: (user_id, report, category, corroborator_count)
    awards: list[tuple[uuid.UUID, FuelReport, str, int]] = []
    for rep in recent_reports:
        # Confirmation taps copy the currently displayed status: they may corroborate other
        # people's reports, but never earn a corroboration reward themselves.
        if rep.is_confirmation:
            continue
        rep_ts = _as_utc(rep.created_at)

        if (
            rep.availability is not None
            and rep.validation_status == ReportValidationStatus.PENDING.value
        ):
            corroborating_avail_users = {
                other.user_id
                for other in recent_reports
                if other.user_id != rep.user_id
                and other.availability == rep.availability
                and abs(_as_utc(other.created_at) - rep_ts) <= window
            }
            if len(corroborating_avail_users) >= min_others:
                rep.validation_status = ReportValidationStatus.CORROBORATED.value
                rep.evaluated_at = now
                awards.append((rep.user_id, rep, "fuel", len(corroborating_avail_users)))

        has_queue_obs = (
            rep.queue_status is not None
            or rep.queue_length is not None
            or rep.waiting_minutes is not None
        )
        if (
            has_queue_obs
            and rep.queue_validation_status == ReportValidationStatus.PENDING.value
        ):
            corroborating_queue_users = {
                other.user_id
                for other in recent_reports
                if other.user_id != rep.user_id
                and _queue_matches(rep, other)
                and abs(_as_utc(other.created_at) - rep_ts) <= window
            }
            if len(corroborating_queue_users) >= min_others:
                rep.queue_validation_status = ReportValidationStatus.CORROBORATED.value
                rep.evaluated_at = now
                awards.append((rep.user_id, rep, "queue", len(corroborating_queue_users)))

    # Phase 2: apply rewards in a deterministic lock order (user_id, report id, category).
    awards.sort(key=lambda a: (str(a[0]), str(a[1].id), a[2]))
    fuel_corroborated = 0
    queue_corroborated = 0
    for user_id, rep, category, corroborators in awards:
        if category == "fuel":
            _, created = apply_trust_adjustment(
                db,
                user_id=user_id,
                raw_delta=settings.trust_reward_fuel_corroborated,
                reason=TrustEventReason.FUEL_REPORT_CORROBORATED.value,
                reference_type=TrustReferenceType.FUEL_REPORT.value,
                reference_id=rep.id,
                event_key=f"fuel_corrob:{rep.id}",
                evidence={"corroborators": corroborators},
                now=now,
            )
            if created:
                author = db.get(Profile, user_id)
                if author is not None:
                    author.validated_reports = max(0, int(author.validated_reports)) + 1
                fuel_corroborated += 1
        else:
            _, created = apply_trust_adjustment(
                db,
                user_id=user_id,
                raw_delta=settings.trust_reward_queue_corroborated,
                reason=TrustEventReason.QUEUE_REPORT_CORROBORATED.value,
                reference_type=TrustReferenceType.FUEL_REPORT.value,
                reference_id=rep.id,
                event_key=f"queue_corrob:{rep.id}",
                evidence={"corroborators": corroborators},
                now=now,
            )
            if created:
                queue_corroborated += 1

    return {
        "fuel_corroborated": fuel_corroborated,
        "queue_corroborated": queue_corroborated,
    }


def evaluate_pending_reports_batch(
    db: Session, limit: int = 200, now: datetime | None = None
) -> dict[str, int]:
    """Scheduled sweep: evaluate recent pending station_fuels and mark expired pending reports inconclusive."""
    if now is None:
        now = datetime.now(timezone.utc)
    expiry_cutoff = now - timedelta(hours=settings.status_expiry_hours)

    # Mark expired pending observations inconclusive (never penalizes unconfirmed/expired reports)
    expired_reports = list(
        db.scalars(
            select(FuelReport)
            .where(
                FuelReport.created_at < expiry_cutoff,
                (FuelReport.validation_status == ReportValidationStatus.PENDING.value)
                | (FuelReport.queue_validation_status == ReportValidationStatus.PENDING.value),
            )
            .limit(limit)
        ).all()
    )
    marked_inconclusive = 0
    for rep in expired_reports:
        if rep.validation_status == ReportValidationStatus.PENDING.value:
            rep.validation_status = ReportValidationStatus.INCONCLUSIVE.value
        if rep.queue_validation_status == ReportValidationStatus.PENDING.value:
            rep.queue_validation_status = ReportValidationStatus.INCONCLUSIVE.value
        rep.evaluated_at = now
        marked_inconclusive += 1

    # Evaluate remaining active pending station_fuels
    station_fuel_ids = list(
        db.scalars(
            select(FuelReport.station_fuel_id)
            .where(
                FuelReport.is_valid.is_(True),
                FuelReport.created_at >= expiry_cutoff,
                (FuelReport.validation_status == ReportValidationStatus.PENDING.value)
                | (FuelReport.queue_validation_status == ReportValidationStatus.PENDING.value),
            )
            .distinct()
            .limit(limit)
        ).all()
    )

    # Commit per station_fuel so locks are held briefly and one failure doesn't undo the whole sweep
    db.commit()
    total_fuel = 0
    total_queue = 0
    for sf_id in station_fuel_ids:
        res = evaluate_recent_reports_for_station_fuel(db, sf_id, now=now)
        db.commit()
        total_fuel += res["fuel_corroborated"]
        total_queue += res["queue_corroborated"]

    return {
        "evaluated_station_fuels": len(station_fuel_ids),
        "fuel_corroborated": total_fuel,
        "queue_corroborated": total_queue,
        "marked_inconclusive": marked_inconclusive,
    }

