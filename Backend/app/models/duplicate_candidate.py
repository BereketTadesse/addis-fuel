import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any
from geoalchemy2 import Geography
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base
from app.models.enums import DuplicateStatus, duplicate_status_enum, osm_element_type_enum

if TYPE_CHECKING:
    from app.models.fuel_station import FuelStation
    from app.models.profile import Profile


class DuplicateCandidate(Base):
    __tablename__ = "duplicate_candidates"
    __table_args__ = (
        CheckConstraint(
            "candidate_station_id IS NULL OR existing_station_id <> candidate_station_id",
            name="no_self_duplicate",
        ),
        CheckConstraint("distance_meters >= 0.0", name="distance_meters_nonnegative"),
        CheckConstraint(
            "similarity_score IS NULL OR (similarity_score >= 0.0 AND similarity_score <= 1.0)",
            name="similarity_score_range",
        ),
        Index(
            "ix_duplicate_candidates_location_gist",
            "candidate_location",
            postgresql_using="gist",
        ),
        Index("ix_duplicate_candidates_status", "status"),
        Index("ix_duplicate_candidates_existing_station_id", "existing_station_id"),
        Index(
            "uq_duplicate_pending_station_pair",
            "existing_station_id",
            "candidate_station_id",
            unique=True,
            postgresql_where=text("status = 'pending' AND candidate_station_id IS NOT NULL"),
        ),
        Index(
            "uq_duplicate_pending_osm",
            "existing_station_id",
            "osm_type",
            "osm_id",
            unique=True,
            postgresql_where=text("status = 'pending' AND osm_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    existing_station_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("fuel_stations.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_station_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("fuel_stations.id", ondelete="CASCADE"),
        nullable=True,
    )
    osm_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    osm_type: Mapped[str | None] = mapped_column(osm_element_type_enum, nullable=True)
    candidate_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    candidate_brand: Mapped[str | None] = mapped_column(String(100), nullable=True)
    candidate_location: Mapped[Any] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False),
        nullable=False,
    )
    distance_meters: Mapped[float] = mapped_column(Float, nullable=False)
    similarity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(
        duplicate_status_enum,
        nullable=False,
        default=DuplicateStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    existing_station: Mapped["FuelStation"] = relationship(
        "FuelStation",
        foreign_keys=[existing_station_id],
        back_populates="duplicate_candidates",
    )
    candidate_station: Mapped["FuelStation | None"] = relationship(
        "FuelStation",
        foreign_keys=[candidate_station_id],
        back_populates="candidate_duplicate_entries",
    )
    reviewed_by_profile: Mapped["Profile | None"] = relationship(
        "Profile",
        back_populates="reviewed_duplicates",
    )

