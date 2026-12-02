import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.dependencies.auth import require_trusted_user
from app.models import Profile
from app.schemas import FuelReportCreate
from app.services.rate_limit import write_rate_limit
from app.services.reporting_service import submit_fuel_report_service

router = APIRouter(prefix="/api/reports", tags=["Reports"])


@router.post(
    "",
    status_code=201,
    summary="Submit a fuel availability or queue report (Auth required)",
    description="Requires registered non-banned user, trust check, 300m GPS proximity, 10/day cap, 60s cooldown, and 15m per-station-fuel cooldown.",
    dependencies=[Depends(write_rate_limit("fuel_report"))],
)
def submit_fuel_report(
    payload: FuelReportCreate,
    profile: Profile = Depends(require_trusted_user(settings.min_trust_for_report)),
    db: Session = Depends(get_db),
):
    try:
        st_uuid = uuid.UUID(payload.station_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid station_id.")

    return submit_fuel_report_service(
        db=db,
        station_id=st_uuid,
        profile=profile,
        fuel_code=payload.fuel_code,
        availability=payload.availability,
        queue_status=payload.queue_status,
        queue_length=payload.queue_length,
        waiting_minutes=payload.waiting_minutes,
        user_lat=payload.user_lat,
        user_lng=payload.user_lng,
        gps_accuracy_meters=payload.gps_accuracy_meters,
    )
