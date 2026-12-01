import uuid
from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base
from app.models.enums import confirmation_decision_enum

if TYPE_CHECKING:
    from app.models.fuel_station import FuelStation
    from app.models.profile import Profile


class StationConfirmation(Base):
    __tablename__ = "station_confirmations"
    __table_args__ = (
        UniqueConstraint("station_id", "user_id", name="uq_station_confirmations_station_user"),
        CheckConstraint(
            "distance_meters IS NULL OR distance_meters >= 0.0",
            name="distance_meters_nonnegative",
        ),
        CheckConstraint(
            "gps_accuracy_meters IS NULL OR gps_accuracy_meters >= 0.0",
            name="gps_accuracy_nonnegative",
        ),
        Index("ix_station_confirmations_station_id", "station_id"),
        Index("ix_station_confirmations_user_id", "user_id"),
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
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(confirmation_decision_enum, nullable=False)
    distance_meters: Mapped[float | None] = mapped_column(Float, nullable=True)
    gps_accuracy_meters: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    station: Mapped["FuelStation"] = relationship(
        "FuelStation",
        back_populates="station_confirmations",
    )
    user: Mapped["Profile"] = relationship(
        "Profile",
        back_populates="station_confirmations",
    )

