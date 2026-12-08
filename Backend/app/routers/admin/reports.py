import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.db import get_db
from app.timeutils import local_day_start
from app.dependencies.auth import require_admin
from app.models import Profile
from app.schemas.admin import (
    CleanupReportsResponse,
    InvalidateReportResponse,
    PaginatedAdminReportsResponse,
)
from app.services.admin_service import invalidate_dashboard_cache
from app.services.audit_service import record_audit_log
from app.services.protection import cleanup_old_fuel_reports
from app.services.reporting_service import (
    invalidate_report_service,
    list_admin_reports_service,
)

router = APIRouter()


@router.get("/reports", response_model=PaginatedAdminReportsResponse, summary="List and filter fuel reports for administrative review")
def list_reports_admin(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    valid_only: bool = Query(default=False),
    station_id: uuid.UUID | None = Query(default=None),
    fuel_code: str | None = Query(default=None),
    user_id: uuid.UUID | None = Query(default=None),
    availability: str | None = Query(default=None),
    queue_status: str | None = Query(default=None),
    validation_status: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    suspicious_only: bool = Query(default=False),
    db: Session = Depends(get_db),
):
    items, total = list_admin_reports_service(
        db,
        limit=limit,
        offset=offset,
        valid_only=valid_only,
        station_id=station_id,
        fuel_code=fuel_code,
        user_id=user_id,
        availability=availability,
        queue_status=queue_status,
        validation_status=validation_status,
        date_from=date_from,
        date_to=date_to,
        suspicious_only=suspicious_only,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/reports/today", response_model=PaginatedAdminReportsResponse, summary="List fuel reports submitted today")
def list_reports_today_admin(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    today_start = local_day_start()
    items, total = list_admin_reports_service(
        db,
        limit=limit,
        offset=offset,
        date_from=today_start,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.patch("/reports/{report_id}/invalidate", response_model=InvalidateReportResponse, summary="Invalidate a fuel report and recalculate status")
@router.post("/reports/{report_id}/invalidate", response_model=InvalidateReportResponse, summary="Invalidate a malicious fuel report")
def invalidate_report(
    report_id: uuid.UUID,
    reason_note: str = Query(..., min_length=3, max_length=300),
    apply_penalty: bool = Query(default=False),
    admin_profile: Profile | None = Depends(require_admin),
    db: Session = Depends(get_db),
):
    res = invalidate_report_service(
        db,
        report_id,
        admin_profile=admin_profile,
        apply_penalty=apply_penalty,
        reason_note=reason_note,
    )
    invalidate_dashboard_cache()
    return res


@router.post("/cleanup-reports", response_model=CleanupReportsResponse, summary="Delete fuel reports older than retention period (30 days)")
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
