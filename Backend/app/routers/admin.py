import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import get_db
from app.dependencies.auth import require_admin
from app.models import (
    DuplicateStatus,
    FuelReport,
    FuelStation,
    Profile,
    SyncLog,
    SyncTriggerType,
    VerificationMethod,
    VerificationStatus,
)
from app.schemas import AdminStationUpdate
from app.schemas.stations import DuplicateResolutionInput
from app.services.duplicate_service import (
    dismiss_duplicate_candidate,
    list_duplicate_candidates,
    resolve_duplicate_merge,
)
from app.services.osm_import import run_osm_import
from app.services.protection import cleanup_old_fuel_reports, recompute_station_fuel_state

router = APIRouter(prefix="/api/admin", tags=["Admin"], dependencies=[Depends(require_admin)])


@router.post("/users/{user_id}/ban", summary="Ban a user account")
def ban_user(user_id: str, db: Session = Depends(get_db)):
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user UUID.")
    profile = db.get(Profile, uid)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    profile.is_banned = True
    db.commit()
    return {"status": "banned", "user_id": str(profile.id)}


@router.post("/users/{user_id}/unban", summary="Unban a user account")
def unban_user(user_id: str, db: Session = Depends(get_db)):
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user UUID.")
    profile = db.get(Profile, uid)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found.")
    profile.is_banned = False
    db.commit()
    return {"status": "active", "user_id": str(profile.id)}


@router.post("/reports/{report_id}/invalidate", summary="Invalidate a malicious fuel report")
def invalidate_report(report_id: str, db: Session = Depends(get_db)):
    try:
        rid = uuid.UUID(report_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid report UUID.")
    report = db.get(FuelReport, rid)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    report.is_valid = False
    db.flush()
    recompute_station_fuel_state(db, report.station_fuel)
    db.commit()
    return {"status": "invalidated", "report_id": str(report.id)}


@router.patch("/stations/{station_id}", summary="Moderate or edit a fuel station")
def update_station_admin(
    station_id: str,
    payload: AdminStationUpdate,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        sid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")
    station = db.get(FuelStation, sid)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")

    updates = payload.model_dump(exclude_none=True)
    for k, v in updates.items():
        setattr(station, k, v)
    if payload.verification_status == VerificationStatus.VERIFIED.value:
        station.verification_method = VerificationMethod.ADMIN.value
        station.verified_at = datetime.now(timezone.utc)
        if admin_profile is not None:
            station.verified_by = admin_profile.id

    db.commit()
    return {
        "id": str(station.id),
        "name": station.name,
        "verification_status": station.verification_status,
        "is_active": station.is_active,
    }


@router.delete("/stations/{station_id}", summary="Soft-delete a fuel station")
def soft_delete_station_admin(station_id: str, db: Session = Depends(get_db)):
    try:
        sid = uuid.UUID(station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station UUID.")
    station = db.get(FuelStation, sid)
    if not station:
        raise HTTPException(status_code=404, detail="Station not found.")
    station.is_active = False
    db.commit()
    return {"id": str(station.id), "is_active": False, "status": "soft_deleted"}


@router.post("/cleanup-reports", summary="Delete fuel reports older than retention period (30 days)")
def run_report_cleanup(db: Session = Depends(get_db)):
    deleted_count = cleanup_old_fuel_reports(db)
    db.commit()
    return {"deleted_reports": deleted_count}


@router.get("/duplicates", summary="List duplicate station candidates for review")
def get_duplicates(
    status: str = DuplicateStatus.PENDING.value,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    return list_duplicate_candidates(db, status=status, limit=limit, offset=offset)


@router.post("/duplicates/{candidate_id}/merge", summary="Link OSM or merge duplicate station")
def merge_duplicate(
    candidate_id: str,
    payload: DuplicateResolutionInput | None = None,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        cid = uuid.UUID(candidate_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid candidate UUID.")
    return resolve_duplicate_merge(
        db,
        cid,
        admin_profile,
        resolution_notes=payload.resolution_notes if payload else None,
    )


@router.post("/duplicates/{candidate_id}/dismiss", summary="Dismiss duplicate candidate")
def dismiss_duplicate(
    candidate_id: str,
    payload: DuplicateResolutionInput | None = None,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    try:
        cid = uuid.UUID(candidate_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid candidate UUID.")
    return dismiss_duplicate_candidate(
        db,
        cid,
        admin_profile,
        resolution_notes=payload.resolution_notes if payload else None,
    )


@router.post("/sync", summary="Manually trigger OpenStreetMap synchronization")
async def trigger_osm_sync():
    try:
        return await run_osm_import(trigger_type=SyncTriggerType.MANUAL.value)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/sync-logs", summary="View OpenStreetMap synchronization history")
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
