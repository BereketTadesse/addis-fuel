import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased
from app.models import (
    FuelReport,
    Profile,
    TrustEventReason,
    TrustScoreEvent,
)


def get_event_by_key(db: Session, event_key: str) -> TrustScoreEvent | None:
    return db.scalars(
        select(TrustScoreEvent).where(TrustScoreEvent.event_key == event_key)
    ).first()


def get_event_by_id(db: Session, event_id: uuid.UUID) -> TrustScoreEvent | None:
    return db.get(TrustScoreEvent, event_id)


def get_reversal_for_event(db: Session, event_id: uuid.UUID) -> TrustScoreEvent | None:
    return db.scalars(
        select(TrustScoreEvent).where(TrustScoreEvent.reversal_of_event_id == event_id)
    ).first()


def sum_positive_trust_today(
    db: Session, user_id: uuid.UUID, day_start: datetime
) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(TrustScoreEvent.score_change), 0)).where(
            TrustScoreEvent.user_id == user_id,
            TrustScoreEvent.created_at >= day_start,
            TrustScoreEvent.score_change > 0,
            TrustScoreEvent.reason.in_(
                [
                    TrustEventReason.FUEL_REPORT_CORROBORATED.value,
                    TrustEventReason.QUEUE_REPORT_CORROBORATED.value,
                    TrustEventReason.STATION_VERIFIED.value,
                    TrustEventReason.STATION_CONFIRMATION_VALIDATED.value,
                ]
            ),
        )
    )
    return Decimal(str(total or 0))


def create_trust_event(db: Session, event: TrustScoreEvent) -> TrustScoreEvent:
    db.add(event)
    db.flush()
    return event


def list_user_trust_events(
    db: Session, user_id: uuid.UUID, limit: int = 20, offset: int = 0
) -> tuple[list[TrustScoreEvent], int]:
    safe_limit = min(max(1, limit), 100)
    safe_offset = max(0, offset)
    total = (
        db.scalar(
            select(func.count(TrustScoreEvent.id)).where(TrustScoreEvent.user_id == user_id)
        )
        or 0
    )
    rows = db.scalars(
        select(TrustScoreEvent)
        .where(TrustScoreEvent.user_id == user_id)
        .order_by(TrustScoreEvent.created_at.desc())
        .limit(safe_limit)
        .offset(safe_offset)
    ).all()
    return list(rows), int(total)


def detect_suspicious_corroboration_pairs(
    db: Session, min_shared: int = 4, limit: int = 30
) -> list[dict]:
    """Rule-based detection of account pairs repeatedly corroborating each other on the same station_fuel."""
    r1 = aliased(FuelReport)
    r2 = aliased(FuelReport)
    p1 = aliased(Profile)
    p2 = aliased(Profile)

    rows = db.execute(
        select(
            r1.user_id.label("user_a"),
            p1.display_name.label("name_a"),
            r2.user_id.label("user_b"),
            p2.display_name.label("name_b"),
            func.count(func.distinct(r1.station_fuel_id)).label("shared_station_fuels"),
            func.count(r1.id).label("co_reports"),
        )
        .join(r2, r1.station_fuel_id == r2.station_fuel_id)
        .join(p1, p1.id == r1.user_id)
        .join(p2, p2.id == r2.user_id)
        .where(
            r1.user_id < r2.user_id,
            r1.is_valid.is_(True),
            r2.is_valid.is_(True),
            func.abs(func.extract("epoch", r1.created_at - r2.created_at)) <= 900,
        )
        .group_by(r1.user_id, p1.display_name, r2.user_id, p2.display_name)
        .having(func.count(r1.id) >= min_shared)
        .order_by(func.count(r1.id).desc())
        .limit(limit)
    ).all()

    return [
        {
            "user_a_id": str(row.user_a),
            "user_a_name": row.name_a,
            "user_b_id": str(row.user_b),
            "user_b_name": row.name_b,
            "shared_station_fuels": int(row.shared_station_fuels),
            "co_reports": int(row.co_reports),
            "flag_reason": "Repeated tight-window corroboration between same accounts",
        }
        for row in rows
    ]

