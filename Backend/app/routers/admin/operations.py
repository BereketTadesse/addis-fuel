import uuid
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.dependencies.auth import require_admin
from app.models import (
    DuplicateStatus,
    Profile,
    SyncLog,
    SyncStatus,
    SyncTriggerType,
    TrustScoreEvent,
)
from app.repositories.trust_event_repository import detect_suspicious_corroboration_pairs
from app.schemas.admin import (
    AdminDuplicateResolveDTO,
    PaginatedAuditLogsResponse,
    SyncAcceptedResponse,
    SyncLogItem,
    SyncResultResponse,
)
from app.schemas.reputation import AdminTrustReversalInput, TrustEventResponse
from app.schemas.stations import DuplicateResolutionInput
from app.services.admin_service import invalidate_dashboard_cache, resolve_duplicate_admin
from app.services.audit_service import list_audit_logs, record_audit_log
from app.services.duplicate_service import (
    dismiss_duplicate_candidate,
    list_duplicate_candidates,
    resolve_duplicate_merge,
)
from app.services.osm_import import run_osm_import
from app.services.reputation_service import reverse_trust_event, serialize_trust_event

logger = logging.getLogger("addis_fuel.admin")

router = APIRouter()


@router.get("/duplicates", summary="List duplicate station candidates for review")
def get_duplicates(
    status: str = Query(default=DuplicateStatus.PENDING.value),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_duplicate_candidates(db, status=status, limit=limit, offset=offset)


@router.post("/duplicates/{candidate_id}/resolve", summary="Resolve a duplicate candidate (merge, dismiss, approve_separate)")
def resolve_duplicate_endpoint(
    candidate_id: uuid.UUID,
    payload: AdminDuplicateResolveDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return resolve_duplicate_admin(
        db,
        candidate_id=candidate_id,
        action=payload.action,
        admin_profile=admin_profile,
        reason=payload.reason,
    )


@router.post("/duplicates/{candidate_id}/merge", summary="Link OSM or merge duplicate station")
def merge_duplicate(
    candidate_id: uuid.UUID,
    payload: DuplicateResolutionInput | None = None,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    res = resolve_duplicate_merge(
        db,
        candidate_id,
        admin_profile,
        resolution_notes=payload.resolution_notes if payload else None,
    )
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="duplicate_merged",
        entity_type="duplicate_candidate",
        entity_id=candidate_id,
        reason=payload.resolution_notes if payload else "Merged duplicate",
    )
    db.commit()
    invalidate_dashboard_cache()
    return res


@router.post("/duplicates/{candidate_id}/dismiss", summary="Dismiss duplicate candidate")
def dismiss_duplicate(
    candidate_id: uuid.UUID,
    payload: DuplicateResolutionInput | None = None,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    res = dismiss_duplicate_candidate(
        db,
        candidate_id,
        admin_profile,
        resolution_notes=payload.resolution_notes if payload else None,
    )
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="duplicate_dismissed",
        entity_type="duplicate_candidate",
        entity_id=candidate_id,
        reason=payload.resolution_notes if payload else "Dismissed duplicate",
    )
    db.commit()
    invalidate_dashboard_cache()
    return res


def run_sync_background() -> None:
    try:
        asyncio.run(run_osm_import(trigger_type=SyncTriggerType.MANUAL.value))
        invalidate_dashboard_cache()
    except RuntimeError as exc:
        logger.warning("osm_sync_background_skipped reason=%s", exc)
    except Exception:
        logger.exception("osm_sync_background_failed")


@router.post("/sync/trigger", status_code=202, response_model=SyncAcceptedResponse, summary="Asynchronously trigger OpenStreetMap synchronization")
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
    from app.routers import admin as admin_pkg

    background_tasks.add_task(admin_pkg._run_sync_background)
    return {"status": "accepted", "message": "OSM synchronization started in background."}


@router.post("/sync", response_model=SyncResultResponse, summary="Manually trigger OpenStreetMap synchronization")
async def trigger_osm_sync():
    try:
        res = await run_osm_import(trigger_type=SyncTriggerType.MANUAL.value)
        invalidate_dashboard_cache()
        return res
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/sync/logs", response_model=list[SyncLogItem], summary="View OpenStreetMap synchronization history")
@router.get("/sync-logs", response_model=list[SyncLogItem], summary="View OpenStreetMap synchronization history", include_in_schema=False)
def get_sync_logs(limit: int = Query(default=30, ge=1, le=100), db: Session = Depends(get_db)):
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


@router.post(
    "/trust-events/{event_id}/reverse",
    response_model=TrustEventResponse,
    summary="Reverse a previous trust score event",
)
def reverse_trust_event_admin(
    event_id: uuid.UUID,
    payload: AdminTrustReversalInput,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ev = reverse_trust_event(
        db,
        event_id=event_id,
        admin_profile=admin_profile,
        reason_note=payload.note,
    )
    record_audit_log(
        db,
        admin_profile=admin_profile,
        action="trust_event_reversed",
        entity_type="trust_score_event",
        entity_id=event_id,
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


@router.get("/audit-logs", response_model=PaginatedAuditLogsResponse, summary="View paginated administrative audit logs")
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

