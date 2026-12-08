import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from app.db import get_db
from app.services.admin_service import get_dashboard_stats
from app.services.monitoring_service import get_db_storage_monitoring

router = APIRouter()


def parse_uuid(raw: str, label: str = "UUID") -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid {label}.")


@router.get("/dashboard", summary="Get aggregated administration dashboard statistics")
def admin_dashboard(
    days: int = Query(default=7, ge=1, le=90),
    db: Session = Depends(get_db),
):
    return get_dashboard_stats(db, days=days)


@router.get("/db-monitoring", summary="View cached PostgreSQL storage, index, and connection statistics")
def get_db_monitoring_admin(db: Session = Depends(get_db)):
    return get_db_storage_monitoring(db)

