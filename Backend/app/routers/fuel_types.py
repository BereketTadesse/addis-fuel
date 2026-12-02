from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import settings
from app.db import get_db
from app.models import FuelType
from app.schemas.stations import FuelTypeResponse
from app.services.cache_service import public_cache
from app.services.rate_limit import rate_limit_dependency

router = APIRouter(prefix="/api/fuel-types", tags=["Fuel Types"])


@router.get(
    "",
    response_model=list[FuelTypeResponse],
    summary="List supported fuel types (Public)",
    dependencies=[Depends(rate_limit_dependency("fuel_types", lambda: settings.rate_limit_public_map_per_min))],
)
def list_fuel_types(response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = f"public, max-age={settings.cache_fuel_types_ttl_seconds}"

    def _load():
        rows = db.scalars(
            select(FuelType).where(FuelType.is_active.is_(True)).order_by(FuelType.id.asc())
        ).all()
        return [
            FuelTypeResponse(id=ft.id, name=ft.name, code=ft.code, is_active=ft.is_active)
            for ft in rows
        ]

    return public_cache.get_or_set("fuel_types:active", settings.cache_fuel_types_ttl_seconds, _load)
