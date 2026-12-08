import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.db import get_db
from app.dependencies.auth import require_admin
from app.models import Profile, TrustReferenceType
from app.repositories.trust_event_repository import list_user_trust_events
from app.routers.admin.overview import parse_uuid
from app.schemas.admin import AdminReasonDTO
from app.schemas.reputation import (
    AdminTrustAdjustmentInput,
    PaginatedTrustHistoryResponse,
    ReputationSummaryResponse,
    TrustEventResponse,
)
from app.services.admin_service import (
    get_admin_user_detail,
    invalidate_dashboard_cache,
    list_active_contributors,
    list_admin_users,
    list_restricted_users,
    set_user_ban_admin,
)
from app.services.audit_service import record_audit_log
from app.services.reputation_service import (
    apply_trust_adjustment,
    serialize_reputation_summary,
    serialize_trust_event,
)

router = APIRouter()


@router.get("/users", summary="List and search registered users")
def admin_list_users(
    search: str | None = Query(default=None),
    banned_only: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_admin_users(db, search=search, banned_only=banned_only, limit=limit, offset=offset)


@router.get("/users/active-contributors", summary="List active non-banned contributing users")
def admin_list_active_contributors(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_active_contributors(db, limit=limit, offset=offset)


@router.get("/users/restricted", summary="List banned or low-trust restricted users")
def admin_list_restricted_users(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_restricted_users(db, limit=limit, offset=offset)


@router.get("/users/{user_id}", summary="View user profile, contributions, and reputation history")
def admin_user_detail(user_id: str, db: Session = Depends(get_db)):
    uid = parse_uuid(user_id, "user UUID")
    return get_admin_user_detail(db, uid)


@router.post("/users/{user_id}/ban", summary="Ban a user account")
def ban_user(
    user_id: str,
    payload: AdminReasonDTO | None = None,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    uid = parse_uuid(user_id, "user UUID")
    return set_user_ban_admin(
        db,
        user_id=uid,
        ban=True,
        admin_profile=admin_profile,
        reason=payload.reason if payload else "Banned by administrator",
    )


@router.post("/users/{user_id}/unban", summary="Unban a user account")
def unban_user(
    user_id: str,
    payload: AdminReasonDTO | None = None,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    uid = parse_uuid(user_id, "user UUID")
    return set_user_ban_admin(
        db,
        user_id=uid,
        ban=False,
        admin_profile=admin_profile,
        reason=payload.reason if payload else "Unbanned by administrator",
    )


@router.get(
    "/users/{user_id}/reputation",
    response_model=ReputationSummaryResponse,
    summary="View a user's trust score and reputation summary",
)
def get_user_reputation_admin(user_id: str, db: Session = Depends(get_db)):
    uid = parse_uuid(user_id, "user UUID")
    profile = db.get(Profile, uid)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    return serialize_reputation_summary(profile)


@router.get(
    "/users/{user_id}/trust-history",
    response_model=PaginatedTrustHistoryResponse,
    summary="View paginated trust score history for a user",
)
def get_user_trust_history_admin(
    user_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    uid = parse_uuid(user_id, "user UUID")
    events, total = list_user_trust_events(db, uid, limit=limit, offset=offset)
    return {
        "items": [serialize_trust_event(ev) for ev in events],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.post(
    "/users/{user_id}/trust-adjustment",
    response_model=TrustEventResponse,
    summary="Apply an administrative trust score adjustment or penalty",
)
def adjust_user_trust_admin(
    user_id: str,
    payload: AdminTrustAdjustmentInput,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    uid = parse_uuid(user_id, "user UUID")
    ev, _ = apply_trust_adjustment(
        db,
        user_id=uid,
        raw_delta=payload.score_delta,
        reason=payload.reason,
        reference_type=TrustReferenceType.MANUAL.value,
        reference_id=None,
        event_key=f"admin_adj:{uid}:{uuid.uuid4()}",
        evidence={"note": payload.note},
        performed_by=admin_profile.id if admin_profile else None,
        bypass_daily_cap=True,
    )
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="trust_adjusted",
        entity_type="profile",
        entity_id=uid,
        previous_values={"trust_score": float(ev.previous_score)},
        new_values={"trust_score": float(ev.new_score), "score_change": float(ev.score_change)},
        reason=payload.note,
    )
    db.commit()
    db.refresh(ev)
    invalidate_dashboard_cache()
    return serialize_trust_event(ev)

