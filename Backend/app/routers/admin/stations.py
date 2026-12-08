import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.db import get_db
from app.dependencies.auth import require_admin
from app.models import FuelStation, Profile
from app.schemas.admin import (
    AdminReasonDTO,
    AdminStationEditDTO,
    AdminStationRejectDTO,
    StationModerationResponse,
    StationSoftDeleteResponse,
)
from app.services.admin_service import (
    approve_station_admin,
    edit_station_admin,
    get_admin_station_detail,
    invalidate_dashboard_cache,
    list_admin_pending_stations,
    list_admin_stations,
    list_fresh_fuel_stations,
    list_inactive_stations,
    list_outdated_fuel_stations,
    list_verified_stations,
    reject_station_admin,
)
from app.services.audit_service import record_audit_log

router = APIRouter()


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


@router.get("/stations/verified", summary="List active verified fuel stations")
def admin_list_verified_stations(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_verified_stations(db, limit=limit, offset=offset)


@router.get("/stations/pending", summary="List pending and under-review stations with verification context")
def admin_list_pending_stations(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_admin_pending_stations(db, limit=limit, offset=offset)


@router.get("/stations/inactive", summary="List inactive or rejected fuel stations")
def admin_list_inactive_stations(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_inactive_stations(db, limit=limit, offset=offset)


@router.get("/stations/fresh-fuel", summary="List verified stations with fresh fuel reports")
def admin_list_fresh_fuel_stations(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_fresh_fuel_stations(db, limit=limit, offset=offset)


@router.get("/stations/outdated", summary="List verified stations with outdated or missing fuel info")
def admin_list_outdated_stations(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_outdated_fuel_stations(db, limit=limit, offset=offset)


@router.get("/stations/{station_id}", summary="Get full administrative details for a fuel station")
def admin_station_detail(station_id: uuid.UUID, db: Session = Depends(get_db)):
    return get_admin_station_detail(db, station_id)


@router.post("/stations/{station_id}/approve", response_model=StationModerationResponse, summary="Approve a pending fuel station")
def admin_approve_station(
    station_id: uuid.UUID,
    payload: AdminReasonDTO | None = None,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return approve_station_admin(
        db,
        station_id=station_id,
        admin_profile=admin_profile,
        reason=payload.reason if payload else "Approved by administrator",
    )


@router.post("/stations/{station_id}/reject", response_model=StationModerationResponse, summary="Reject or mark a station for review")
def admin_reject_station(
    station_id: uuid.UUID,
    payload: AdminStationRejectDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return reject_station_admin(
        db,
        station_id=station_id,
        admin_profile=admin_profile,
        reason=payload.reason,
        is_fake=payload.is_fake,
        mark_under_review=payload.mark_under_review,
    )


@router.patch("/stations/{station_id}", response_model=StationModerationResponse, summary="Edit or deactivate/reactivate a fuel station")
def update_station_admin(
    station_id: uuid.UUID,
    payload: AdminStationEditDTO,
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    updates = payload.model_dump(exclude_none=True, exclude={"fuel_codes", "reason"})
    return edit_station_admin(
        db,
        station_id=station_id,
        payload_dict=updates,
        fuel_codes=payload.fuel_codes,
        reason=payload.reason,
        admin_profile=admin_profile,
    )


@router.delete("/stations/{station_id}", response_model=StationSoftDeleteResponse, summary="Soft-delete (deactivate) a fuel station")
def soft_delete_station_admin(
    station_id: uuid.UUID,
    reason: str = Query(..., min_length=3, max_length=300),
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    station = db.get(FuelStation, station_id)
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
