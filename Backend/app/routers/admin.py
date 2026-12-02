import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.services.rate_limit import rate_limit_dependency
from app.db import get_db
from app.dependencies.auth import require_admin
from app.models import (
    DuplicateStatus,
    FuelStation,
    Profile,
    SyncLog,
    SyncStatus,
    SyncTriggerType,
    TrustReferenceType,
    TrustScoreEvent,
)
from app.repositories.trust_event_repository import (
    detect_suspicious_corroboration_pairs,
    list_user_trust_events,
)
from app.schemas.admin import (
    AdminDuplicateResolveDTO,
    AdminReasonDTO,
    AdminStationEditDTO,
    AdminStationRejectDTO,
)
from app.schemas.reputation import (
    AdminTrustAdjustmentInput,
    AdminTrustReversalInput,
    PaginatedTrustHistoryResponse,
    ReputationSummaryResponse,
    TrustEventResponse,
)
from app.services.admin_service import (
    approve_station_admin,
    edit_station_admin,
    get_admin_station_detail,
    get_admin_user_detail,
    get_dashboard_stats,
    invalidate_dashboard_cache,
    list_admin_pending_stations,
    list_admin_stations,
    list_admin_users,
    reject_station_admin,
    resolve_duplicate_admin,
    set_user_ban_admin,
)
from app.services.audit_service import list_audit_logs, record_audit_log
from app.services.monitoring_service import get_db_storage_monitoring
from app.services.duplicate_service import (
    list_duplicate_candidates,
)
from app.services.osm_import import run_osm_import
from app.services.protection import cleanup_old_fuel_reports
from app.services.reporting_service import (
    invalidate_report_service,
    list_admin_reports_service,
)
from app.services.reputation_service import (
    apply_trust_adjustment,
    reverse_trust_event,
    serialize_reputation_summary,
    serialize_trust_event,
)

logger = logging.getLogger("addis_fuel.admin")

router = APIRouter(
    prefix="/api/admin",
    tags=["Admin"],
    # Rate limit runs first so failed admin attempts (e.g. guessing X-Admin-Key) are throttled too
    dependencies=[
        Depends(
            rate_limit_dependency(
                "admin", lambda: settings.rate_limit_admin_per_min, prefer_user_id=True
            )
        ),
        Depends(require_admin),
    ],
)


def _parse_uuid(raw: str, label: str = "UUID") -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid {label}.")


# ---------------------------------------------------------------------------
# Dashboard Overview
# ---------------------------------------------------------------------------


@router.get("/dashboard", summary="Get aggregated administration dashboard statistics")
def admin_dashboard(
    days: int = Query(default=7, ge=1, le=90),
    db: Session = Depends(get_db),
):
    return get_dashboard_stats(db, days=days)


# ---------------------------------------------------------------------------
# Fuel Station & Pending Verification Management
# ---------------------------------------------------------------------------


@router.get("/stations", summary="List and filter all fuel stations")
def admin_list_stations(
    search: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    source: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_admin_stations(
        db,
        search=search,
        verification_status=verification_status,
        source=source,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.get("/stations/pending", summary="List pending and under-review stations with verification context")
def admin_list_pending_stations(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_admin_pending_stations(db, limit=limit, offset=offset)


@router.get("/stations/{station_id}", summary="Get full administrative details for a fuel station")
def admin_station_detail(station_id: str, db: Session = Depends(get_db)):
    sid = _parse_uuid(station_id, "station UUID")
    return get_admin_station_detail(db, sid)


@router.post("/stations/{station_id}/approve", summary="Approve a pending fuel station")
def admin_approve_station(
    station_id: str,
    payload: AdminReasonDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    sid = _parse_uuid(station_id, "station UUID")
    return approve_station_admin(
        db,
        station_id=sid,
        admin_profile=admin_profile,
        reason=payload.reason,
    )


@router.post("/stations/{station_id}/reject", summary="Reject or mark a station for review")
def admin_reject_station(
    station_id: str,
    payload: AdminStationRejectDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    sid = _parse_uuid(station_id, "station UUID")
    return reject_station_admin(
        db,
        station_id=sid,
        admin_profile=admin_profile,
        reason=payload.reason,
        is_fake=payload.is_fake,
        mark_under_review=payload.mark_under_review,
    )


@router.patch("/stations/{station_id}", summary="Edit station details, location, fuel types or active status")
def update_station_admin(
    station_id: str,
    payload: AdminStationEditDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Approval, rejection and fake-station penalties go through /approve and /reject so the
    reputation rules always run; this endpoint only edits details and the active flag."""
    sid = _parse_uuid(station_id, "station UUID")
    updates = payload.model_dump(exclude_none=True, exclude={"fuel_codes", "reason"})
    return edit_station_admin(
        db,
        station_id=sid,
        payload_dict=updates,
        fuel_codes=payload.fuel_codes,
        reason=payload.reason,
        admin_profile=admin_profile,
    )


@router.delete("/stations/{station_id}", summary="Soft-delete (deactivate) a fuel station")
def soft_delete_station_admin(
    station_id: str,
    reason: str = Query(..., min_length=3, max_length=300),
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    sid = _parse_uuid(station_id, "station UUID")
    station = db.get(FuelStation, sid)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    prev = {"is_active": station.is_active}
    station.is_active = False
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="station_deactivated",
        entity_type="fuel_station",
        entity_id=station.id,
        previous_values=prev,
        new_values={"is_active": False},
        reason=reason,
    )
    db.commit()
    invalidate_dashboard_cache()
    return {"id": str(station.id), "is_active": False, "status": "soft_deleted"}


# ---------------------------------------------------------------------------
# User Management
# ---------------------------------------------------------------------------


@router.get("/users", summary="List and search registered users")
def admin_list_users(
    search: str | None = Query(default=None),
    banned_only: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_admin_users(db, search=search, banned_only=banned_only, limit=limit, offset=offset)


@router.get("/users/{user_id}", summary="View user profile, contributions, and reputation history")
def admin_user_detail(user_id: str, db: Session = Depends(get_db)):
    uid = _parse_uuid(user_id, "user UUID")
    return get_admin_user_detail(db, uid)


@router.post("/users/{user_id}/ban", summary="Ban a user account")
def ban_user(
    user_id: str,
    payload: AdminReasonDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    uid = _parse_uuid(user_id, "user UUID")
    return set_user_ban_admin(
        db,
        user_id=uid,
        ban=True,
        admin_profile=admin_profile,
        reason=payload.reason,
    )


@router.post("/users/{user_id}/unban", summary="Unban a user account")
def unban_user(
    user_id: str,
    payload: AdminReasonDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    uid = _parse_uuid(user_id, "user UUID")
    return set_user_ban_admin(
        db,
        user_id=uid,
        ban=False,
        admin_profile=admin_profile,
        reason=payload.reason,
    )


# ---------------------------------------------------------------------------
# Fuel Report Moderation & Cleanup
# ---------------------------------------------------------------------------


@router.get("/reports", summary="List and filter fuel reports for administrative review")
def list_reports_admin(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    valid_only: bool = Query(default=False),
    station_id: str | None = Query(default=None),
    fuel_code: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    availability: str | None = Query(default=None),
    queue_status: str | None = Query(default=None),
    validation_status: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    suspicious_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    st_uuid = _parse_uuid(station_id, "station_id") if station_id else None
    u_uuid = _parse_uuid(user_id, "user_id") if user_id else None
    items, total = list_admin_reports_service(
        db,
        limit=limit,
        offset=offset,
        valid_only=valid_only,
        station_id=st_uuid,
        fuel_code=fuel_code,
        user_id=u_uuid,
        availability=availability,
        queue_status=queue_status,
        validation_status=validation_status,
        date_from=date_from,
        date_to=date_to,
        suspicious_only=suspicious_only,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("/reports/{report_id}/invalidate", summary="Invalidate a malicious fuel report")
def invalidate_report(
    report_id: str,
    apply_penalty: bool = Query(default=False),
    reason_note: str = Query(..., min_length=3, max_length=300),
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    rid = _parse_uuid(report_id, "report UUID")
    res = invalidate_report_service(
        db,
        rid,
        admin_profile=admin_profile,
        apply_penalty=apply_penalty,
        reason_note=reason_note,
    )
    invalidate_dashboard_cache()
    return res


@router.post("/cleanup-reports", summary="Delete fuel reports older than retention period (30 days)")
def run_report_cleanup(
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    deleted_count = cleanup_old_fuel_reports(db)
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="reports_cleanup_executed",
        entity_type="fuel_report",
        new_values={"deleted_reports": deleted_count},
        reason="Manual 30-day retention cleanup",
    )
    db.commit()
    return {"deleted_reports": deleted_count}


# ---------------------------------------------------------------------------
# Duplicate Station Management
# ---------------------------------------------------------------------------


@router.get("/duplicates", summary="List duplicate station candidates for review")
def get_duplicates(
    status: str = DuplicateStatus.PENDING.value,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    return list_duplicate_candidates(db, status=status, limit=limit, offset=offset)


@router.post("/duplicates/{candidate_id}/resolve", summary="Resolve a duplicate candidate (merge, dismiss, approve_separate)")
def resolve_duplicate_endpoint(
    candidate_id: str,
    payload: AdminDuplicateResolveDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cid = _parse_uuid(candidate_id, "candidate UUID")
    return resolve_duplicate_admin(
        db,
        candidate_id=cid,
        action=payload.action,
        admin_profile=admin_profile,
        reason=payload.reason,
    )


# ---------------------------------------------------------------------------
# OpenStreetMap Synchronization Management
# ---------------------------------------------------------------------------


def _run_sync_background() -> None:
    try:
        asyncio.run(run_osm_import(trigger_type=SyncTriggerType.MANUAL.value))
        invalidate_dashboard_cache()
    except RuntimeError as exc:
        # Another sync started first; run_osm_import refused to start a second one.
        logger.warning("osm_sync_skipped reason=%s", exc)
    except Exception:
        logger.exception("osm_sync_background_failed")


@router.post("/sync/trigger", status_code=202, summary="Asynchronously trigger OpenStreetMap synchronization")
def trigger_osm_sync_async(
    background_tasks: BackgroundTasks,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
    running = db.scalars(
        select(SyncLog)
        .where(SyncLog.status == SyncStatus.RUNNING.value, SyncLog.started_at > cutoff)
        .limit(1)
    ).first()
    if running is not None:
        raise HTTPException(status_code=409, detail="An OSM synchronization job is already running.")

    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="osm_sync_triggered",
        entity_type="sync_log",
        reason="Manual OSM synchronization triggered",
    )
    db.commit()
    background_tasks.add_task(_run_sync_background)
    return {"status": "accepted", "message": "OSM synchronization started in background."}


@router.get("/sync/logs", summary="View OpenStreetMap synchronization history")
def get_sync_logs(limit: int = 30, db: Session = Depends(get_db)):
    rows = db.scalars(
        select(SyncLog).order_by(SyncLog.started_at.desc()).limit(min(max(1, limit), 100))
    ).all()
    return [
        {
            "id": str(r.id),
            "trigger_type": r.trigger_type,
            "status": r.status,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
            "total_fetched": r.total_fetched,
            "total_inserted": r.total_inserted,
            "total_updated": r.total_updated,
            "total_skipped": r.total_skipped,
            "duplicates_found": r.duplicates_found,
            "error_message": r.error_message,
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Reputation & Audit Logs
# ---------------------------------------------------------------------------


@router.get("/reputation", summary="Overview of suspicious activity and recent trust score events")
def admin_reputation_overview(
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    suspicious = detect_suspicious_corroboration_pairs(
        db, min_shared=settings.suspicious_pair_min_corroborations, limit=limit
    )
    recent_events = db.scalars(
        select(TrustScoreEvent).order_by(TrustScoreEvent.created_at.desc()).limit(limit)
    ).all()
    return {
        "suspicious_activity": suspicious,
        "recent_events": [serialize_trust_event(ev) for ev in recent_events],
    }


@router.get(
    "/users/{user_id}/reputation",
    response_model=ReputationSummaryResponse,
    summary="View a user's trust score and reputation summary",
)
def get_user_reputation_admin(user_id: str, db: Session = Depends(get_db)):
    uid = _parse_uuid(user_id, "user UUID")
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
    uid = _parse_uuid(user_id, "user UUID")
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
    uid = _parse_uuid(user_id, "user UUID")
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


@router.post(
    "/trust-events/{event_id}/reverse",
    response_model=TrustEventResponse,
    summary="Reverse a previous trust score event",
)
def reverse_trust_event_admin(
    event_id: str,
    payload: AdminTrustReversalInput,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    eid = _parse_uuid(event_id, "event UUID")
    ev = reverse_trust_event(
        db,
        event_id=eid,
        admin_profile=admin_profile,
        reason_note=payload.note,
    )
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="trust_event_reversed",
        entity_type="trust_score_event",
        entity_id=eid,
        new_values={"reversal_event_id": str(ev.id), "score_change": float(ev.score_change)},
        reason=payload.note,
    )
    db.commit()
    db.refresh(ev)
    invalidate_dashboard_cache()
    return serialize_trust_event(ev)


@router.get(
    "/reputation/suspicious-activity",
    summary="List rule-based suspicious corroboration patterns for review",
)
def get_suspicious_reputation_activity(
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return {
        "items": detect_suspicious_corroboration_pairs(
            db,
            min_shared=settings.suspicious_pair_min_corroborations,
            limit=limit,
        )
    }


@router.get("/audit-logs", summary="View paginated administrative audit logs")
def get_audit_logs_admin(
    action: str | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    items, total = list_audit_logs(
        db, action=action, entity_type=entity_type, limit=limit, offset=offset
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/db-monitoring", summary="View cached PostgreSQL storage, index, and connection statistics")
def get_db_monitoring_admin(db: Session = Depends(get_db)):
    return get_db_storage_monitoring(db)
