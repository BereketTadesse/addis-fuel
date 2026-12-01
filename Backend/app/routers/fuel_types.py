from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import FuelType
from app.schemas.stations import FuelTypeResponse

router = APIRouter(prefix="/api/fuel-types", tags=["Fuel Types"])


@router.get(
    "",
    response_model=list[FuelTypeResponse],
    summary="List supported fuel types (Public)",
)
def list_fuel_types(db: Session = Depends(get_db)):
    rows = db.scalars(
        select(FuelType).where(FuelType.is_active.is_(True)).order_by(FuelType.id.asc())
    ).all()
    return [
        FuelTypeResponse(id=ft.id, name=ft.name, code=ft.code, is_active=ft.is_active)
        for ft in rows
    ]

