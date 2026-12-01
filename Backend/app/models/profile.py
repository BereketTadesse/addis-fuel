import uuid
from typing import TYPE_CHECKING
from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin
from app.models.enums import UserRole, user_role_enum

if TYPE_CHECKING:
    from app.models.duplicate_candidate import DuplicateCandidate
    from app.models.fuel_report import FuelReport
    from app.models.fuel_station import FuelStation
    from app.models.station_confirmation import StationConfirmation
    from app.models.sync_log import SyncLog


class Profile(TimestampMixin, Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint("trust_score >= 0.0 AND trust_score <= 1.0", name="trust_score_range"),
        Index(
            "uq_profiles_phone_number",
            "phone_number",
            unique=True,
            postgresql_where=text("phone_number IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("auth.users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    display_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone_number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    role: Mapped[str] = mapped_column(
        user_role_enum,
        nullable=False,
        default=UserRole.DRIVER.value,
        server_default=text("'driver'"),
    )
    trust_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.5,
        server_default=text("0.5"),
    )
    is_banned: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    added_stations: Mapped[list["FuelStation"]] = relationship(
        "FuelStation",
        foreign_keys="FuelStation.added_by",
        back_populates="added_by_profile",
    )
    verified_stations: Mapped[list["FuelStation"]] = relationship(
        "FuelStation",
        foreign_keys="FuelStation.verified_by",
        back_populates="verified_by_profile",
    )
    fuel_reports: Mapped[list["FuelReport"]] = relationship(
        "FuelReport",
        back_populates="user",
    )
    station_confirmations: Mapped[list["StationConfirmation"]] = relationship(
        "StationConfirmation",
        back_populates="user",
    )
    triggered_syncs: Mapped[list["SyncLog"]] = relationship(
        "SyncLog",
        back_populates="triggered_by_profile",
    )
    reviewed_duplicates: Mapped[list["DuplicateCandidate"]] = relationship(
        "DuplicateCandidate",
        back_populates="reviewed_by_profile",
    )

