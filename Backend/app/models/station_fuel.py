import uuid
from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin
from app.models.enums import (
    FuelAvailabilityStatus,
    QueueStatus,
    fuel_availability_status_enum,
    queue_status_enum,
)

if TYPE_CHECKING:
    from app.models.fuel_report import FuelReport
    from app.models.fuel_station import FuelStation
    from app.models.fuel_type import FuelType


class StationFuel(TimestampMixin, Base):
    __tablename__ = "station_fuels"
    __table_args__ = (
        UniqueConstraint("station_id", "fuel_type_id", name="uq_station_fuels_station_fuel_type"),
        CheckConstraint("queue_length IS NULL OR queue_length >= 0", name="queue_length_nonnegative"),
        CheckConstraint(
            "waiting_minutes IS NULL OR waiting_minutes >= 0", name="waiting_minutes_nonnegative"
        ),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
            name="confidence_score_range",
        ),
        Index("ix_station_fuels_station_id", "station_id"),
        Index("ix_station_fuels_fuel_type_id", "fuel_type_id"),
        Index("ix_station_fuels_current_status", "current_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("fuel_stations.id", ondelete="CASCADE"),
        nullable=False,
    )
    fuel_type_id: Mapped[int] = mapped_column(
        SmallInteger,
        ForeignKey("fuel_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    current_status: Mapped[str] = mapped_column(
        fuel_availability_status_enum,
        nullable=False,
        default=FuelAvailabilityStatus.UNKNOWN.value,
        server_default=text("'unknown'"),
    )
    queue_status: Mapped[str] = mapped_column(
        queue_status_enum,
        nullable=False,
        default=QueueStatus.UNKNOWN.value,
        server_default=text("'unknown'"),
    )
    queue_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    waiting_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    has_conflicting_reports: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    last_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    queue_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    station: Mapped["FuelStation"] = relationship(
        "FuelStation",
        back_populates="station_fuels",
    )
    fuel_type: Mapped["FuelType"] = relationship(
        "FuelType",
        back_populates="station_fuels",
    )
    fuel_reports: Mapped[list["FuelReport"]] = relationship(
        "FuelReport",
        back_populates="station_fuel",
        cascade="all, delete-orphan",
    )

