import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any
from geoalchemy2 import Geography
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, TimestampMixin
from app.models.enums import (
    VerificationStatus,
    station_source_enum,
    verification_method_enum,
    verification_status_enum,
)

if TYPE_CHECKING:
    from app.models.duplicate_candidate import DuplicateCandidate
    from app.models.profile import Profile
    from app.models.station_confirmation import StationConfirmation
    from app.models.station_fuel import StationFuel
    from app.models.station_osm_link import StationOsmLink


class FuelStation(TimestampMixin, Base):
    __tablename__ = "fuel_stations"
    __table_args__ = (
        Index("ix_fuel_stations_location_gist", "location", postgresql_using="gist"),
        Index("ix_fuel_stations_verification_status", "verification_status"),
        Index("ix_fuel_stations_is_active", "is_active"),
        Index("ix_fuel_stations_source", "source"),
        Index("ix_fuel_stations_added_by", "added_by"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(100), nullable=True)
    location: Mapped[Any] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(station_source_enum, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        verification_status_enum,
        nullable=False,
        default=VerificationStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    verification_method: Mapped[str | None] = mapped_column(
        verification_method_enum,
        nullable=True,
    )
    added_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    added_by_profile: Mapped["Profile | None"] = relationship(
        "Profile",
        foreign_keys=[added_by],
        back_populates="added_stations",
    )
    verified_by_profile: Mapped["Profile | None"] = relationship(
        "Profile",
        foreign_keys=[verified_by],
        back_populates="verified_stations",
    )
    station_fuels: Mapped[list["StationFuel"]] = relationship(
        "StationFuel",
        back_populates="station",
        cascade="all, delete-orphan",
    )
    station_confirmations: Mapped[list["StationConfirmation"]] = relationship(
        "StationConfirmation",
        back_populates="station",
        cascade="all, delete-orphan",
    )
    station_osm_links: Mapped[list["StationOsmLink"]] = relationship(
        "StationOsmLink",
        back_populates="station",
        cascade="all, delete-orphan",
    )
    duplicate_candidates: Mapped[list["DuplicateCandidate"]] = relationship(
        "DuplicateCandidate",
        foreign_keys="DuplicateCandidate.existing_station_id",
        back_populates="existing_station",
    )
    candidate_duplicate_entries: Mapped[list["DuplicateCandidate"]] = relationship(
        "DuplicateCandidate",
        foreign_keys="DuplicateCandidate.candidate_station_id",
        back_populates="candidate_station",
    )

