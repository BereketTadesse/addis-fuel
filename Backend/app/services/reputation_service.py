import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.timeutils import local_day_start
from app.models import (
    ConfirmationDecision,
    FuelStation,
    Profile,
    StationConfirmation,
    TrustEventReason,
    TrustReferenceType,
    TrustScoreEvent,
)
from app.repositories.trust_event_repository import (
    create_trust_event,
    get_event_by_id,
    get_event_by_key,
    get_reversal_for_event,
    sum_positive_trust_today,
)

QUANT = Decimal("0.0001")
MIN_SCORE = Decimal("0.0000")
MAX_SCORE = Decimal("1.0000")


def _q(val: float | Decimal) -> Decimal:
    return Decimal(str(val)).quantize(QUANT, rounding=ROUND_HALF_UP)


def get_reputation_level(score: float) -> str:
    if score >= 0.90:
        return "Highly trusted contributor"
    if score >= 0.70:
        return "Trusted contributor"
    if score >= 0.50:
        return "Regular contributor"
    if score >= 0.30:
        return "Low-trust contributor"
    return "Restricted contributor"


def get_user_privileges(profile: Profile) -> list[dict]:
    score = float(profile.trust_score)
    active = not profile.is_banned
    return [
        {
            "operation": "report_fuel_availability",
            "label": "Report fuel availability",
            "min_trust_score": settings.min_trust_for_report,
            "allowed": active and score >= settings.min_trust_for_report,
        },
        {
            "operation": "report_queue",
            "label": "Report queue conditions",
            "min_trust_score": settings.min_trust_for_report,
            "allowed": active and score >= settings.min_trust_for_report,
        },
        {
            "operation": "confirm_fuel_availability",
            "label": "Confirm existing fuel reports",
            "min_trust_score": settings.min_trust_for_report,
            "allowed": active and score >= settings.min_trust_for_report,
        },
        {
            "operation": "add_station",
            "label": "Add a missing station",
            "min_trust_score": settings.min_trust_for_station_submit,
            "allowed": active and score >= settings.min_trust_for_station_submit,
        },
        {
            "operation": "verify_station",
            "label": "Verify pending station existence",
            "min_trust_score": settings.min_trust_for_station_confirm,
            "allowed": active and score >= settings.min_trust_for_station_confirm,
        },
    ]


def serialize_reputation_summary(profile: Profile) -> dict:
    score = round(float(profile.trust_score), 4)
    return {
        "user_id": str(profile.id),
        "display_name": profile.display_name,
        "trust_score": score,
        "reputation_level": get_reputation_level(score),
        "is_banned": profile.is_banned,
        "total_reports": profile.total_reports,
        "validated_reports": profile.validated_reports,
        "invalidated_reports": profile.invalidated_reports,
        "verified_stations_added": profile.verified_stations_added,
        "successful_confirmations": profile.successful_confirmations,
        "last_trust_update_at": profile.last_trust_update_at,
        "last_active_at": profile.last_active_at,
        "privileges": get_user_privileges(profile),
    }


def serialize_trust_event(ev: TrustScoreEvent) -> dict:
    return {
        "id": str(ev.id),
        "user_id": str(ev.user_id),
        "previous_score": float(ev.previous_score),
        "new_score": float(ev.new_score),
        "score_change": float(ev.score_change),
        "reason": ev.reason,
        "reference_id": str(ev.reference_id) if ev.reference_id else None,
        "reference_type": ev.reference_type,
        "event_key": ev.event_key,
        "evidence": ev.evidence,
        "performed_by": str(ev.performed_by) if ev.performed_by else None,
        "reversal_of_event_id": str(ev.reversal_of_event_id) if ev.reversal_of_event_id else None,
        "created_at": ev.created_at,
    }


def apply_trust_adjustment(
    db: Session,
    *,
    user_id: uuid.UUID,
    raw_delta: float,
    reason: str,
    reference_type: str,
    reference_id: uuid.UUID | None,
    event_key: str,
    evidence: dict | None = None,
    performed_by: uuid.UUID | None = None,
    reversal_of_event_id: uuid.UUID | None = None,
    bypass_daily_cap: bool = False,
    now: datetime | None = None,
) -> tuple[TrustScoreEvent, bool]:
    """
    Transactionally apply a bounded, idempotent trust score adjustment with profile row lock.
    Returns (event, created_new).
    """
    if now is None:
        now = datetime.now(timezone.utc)

    profile = db.scalars(
        select(Profile).where(Profile.id == user_id).with_for_update()
    ).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="User profile not found.")

    existing = get_event_by_key(db, event_key)
    if existing is not None:
        return existing, False

    prev_score = _q(profile.trust_score)
    delta = _q(raw_delta)

    if delta > 0 and not bypass_daily_cap:
        day_start = local_day_start(now)
        gained_today = sum_positive_trust_today(db, user_id, day_start)
        cap = _q(settings.trust_daily_positive_cap)
        remaining = max(Decimal("0.0000"), cap - gained_today)
        delta = min(delta, remaining)

    new_score = min(MAX_SCORE, max(MIN_SCORE, prev_score + delta))
    applied_change = (new_score - prev_score).quantize(QUANT, rounding=ROUND_HALF_UP)

    profile.trust_score = float(new_score)
    profile.last_trust_update_at = now

    ev = TrustScoreEvent(
        user_id=user_id,
        previous_score=prev_score,
        new_score=new_score,
        score_change=applied_change,
        reason=reason,
        reference_id=reference_id,
        reference_type=reference_type,
        event_key=event_key,
        evidence=evidence,
        performed_by=performed_by,
        reversal_of_event_id=reversal_of_event_id,
        created_at=now,
    )
    create_trust_event(db, ev)
    return ev, True


def reverse_trust_event(
    db: Session,
    *,
    event_id: uuid.UUID,
    admin_profile: Profile | None,
    reason_note: str,
    now: datetime | None = None,
) -> TrustScoreEvent:
    original = get_event_by_id(db, event_id)
    if original is None:
        raise HTTPException(status_code=404, detail="Trust score event not found.")
    if original.reversal_of_event_id is not None:
        raise HTTPException(status_code=400, detail="Cannot reverse a reversal event.")

    already_reversed = get_reversal_for_event(db, original.id)
    if already_reversed is not None:
        raise HTTPException(status_code=409, detail="This trust score event has already been reversed.")

    ev, _ = apply_trust_adjustment(
        db,
        user_id=original.user_id,
        raw_delta=float(-original.score_change),
        reason=TrustEventReason.REWARD_REVERSAL.value,
        reference_type=TrustReferenceType.TRUST_SCORE_EVENT.value,
        reference_id=original.id,
        event_key=f"reversal:{original.id}",
        evidence={"note": reason_note, "reversed_reason": original.reason},
        performed_by=admin_profile.id if admin_profile else None,
        reversal_of_event_id=original.id,
        bypass_daily_cap=True,
        now=now,
    )
    return ev


def reward_verified_station(
    db: Session,
    station: FuelStation,
    *,
    now: datetime | None = None,
) -> None:
    """Reward station creator (+0.05) and eligible positive confirmers (+0.03) once.

    Profiles are locked in ascending user_id order to avoid deadlocks with concurrent rewards.
    """
    if now is None:
        now = datetime.now(timezone.utc)

    # (user_id, kind, reference) — kind is "creator" or "confirmer"
    recipients: list[tuple[uuid.UUID, str, uuid.UUID]] = []
    if station.added_by is not None:
        recipients.append((station.added_by, "creator", station.id))

    confirmations = db.scalars(
        select(StationConfirmation).where(
            StationConfirmation.station_id == station.id,
            StationConfirmation.decision == ConfirmationDecision.CONFIRM.value,
        )
    ).all()
    for conf in confirmations:
        if station.added_by is not None and conf.user_id == station.added_by:
            continue
        recipients.append((conf.user_id, "confirmer", conf.id))

    recipients.sort(key=lambda r: (str(r[0]), r[1], str(r[2])))
    for user_id, kind, ref_id in recipients:
        profile = db.get(Profile, user_id)
        if profile is None or profile.is_banned:
            continue
        if kind == "creator":
            _, created = apply_trust_adjustment(
                db,
                user_id=user_id,
                raw_delta=settings.trust_reward_station_verified,
                reason=TrustEventReason.STATION_VERIFIED.value,
                reference_type=TrustReferenceType.FUEL_STATION.value,
                reference_id=ref_id,
                event_key=f"station_verified:{ref_id}",
                evidence={"verification_method": station.verification_method},
                now=now,
            )
            if created:
                profile.verified_stations_added = max(0, int(profile.verified_stations_added)) + 1
        else:
            _, created = apply_trust_adjustment(
                db,
                user_id=user_id,
                raw_delta=settings.trust_reward_station_confirm,
                reason=TrustEventReason.STATION_CONFIRMATION_VALIDATED.value,
                reference_type=TrustReferenceType.STATION_CONFIRMATION.value,
                reference_id=ref_id,
                event_key=f"station_confirm:{ref_id}",
                evidence={"station_id": str(station.id)},
                now=now,
            )
            if created:
                profile.successful_confirmations = max(0, int(profile.successful_confirmations)) + 1


def penalize_fake_station(
    db: Session,
    station: FuelStation,
    *,
    admin_profile: Profile | None,
    notes: str | None = None,
    now: datetime | None = None,
) -> TrustScoreEvent | None:
    """Apply fake_station penalty (-0.15) to creator once when deliberately fake."""
    if station.added_by is None:
        return None
    ev, _ = apply_trust_adjustment(
        db,
        user_id=station.added_by,
        raw_delta=settings.trust_penalty_fake_station,
        reason=TrustEventReason.FAKE_STATION.value,
        reference_type=TrustReferenceType.FUEL_STATION.value,
        reference_id=station.id,
        event_key=f"fake_station:{station.id}",
        evidence={"note": notes or "Confirmed fake station submission"},
        performed_by=admin_profile.id if admin_profile else None,
        bypass_daily_cap=True,
        now=now,
    )
    return ev

