import uuid
from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base
from app.models.enums import report_availability_enum, report_queue_status_enum

if TYPE_CHECKING:
    from app.models.profile import Profile
    from app.models.station_fuel import StationFuel


class FuelReport(Base):
    __tablename__ = "fuel_reports"
    __table_args__ = (
        CheckConstraint(
            "availability IS NOT NULL OR queue_status IS NOT NULL "
            "OR queue_length IS NOT NULL OR waiting_minutes IS NOT NULL",
            name="at_least_one_observation",
        ),
        CheckConstraint("queue_length IS NULL OR queue_length >= 0", name="queue_length_nonnegative"),
        CheckConstraint(
            "waiting_minutes IS NULL OR waiting_minutes >= 0", name="waiting_minutes_nonnegative"
        ),
        Index("ix_fuel_reports_station_fuel_id", "station_fuel_id"),
        Index("ix_fuel_reports_user_id", "user_id"),
        Index("ix_fuel_reports_created_at", "created_at"),
        Index("ix_fuel_reports_station_fuel_created_at", "station_fuel_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    station_fuel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("station_fuels.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    availability: Mapped[str | None] = mapped_column(report_availability_enum, nullable=True)
    queue_status: Mapped[str | None] = mapped_column(report_queue_status_enum, nullable=True)
    queue_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    waiting_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_valid: Mapped[bool] = mapped_column(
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

    station_fuel: Mapped["StationFuel"] = relationship(
        "StationFuel",
        back_populates="fuel_reports",
    )
    user: Mapped["Profile"] = relationship(
        "Profile",
        back_populates="fuel_reports",
    )

