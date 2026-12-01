from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import Boolean, DateTime, SmallInteger, String, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.station_fuel import StationFuel


class FuelType(Base):
    __tablename__ = "fuel_types"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    station_fuels: Mapped[list["StationFuel"]] = relationship(
        "StationFuel",
        back_populates="fuel_type",
    )

