import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any
from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base
from app.models.enums import osm_element_type_enum

if TYPE_CHECKING:
    from app.models.fuel_station import FuelStation


class StationOsmLink(Base):
    __tablename__ = "station_osm_links"
    __table_args__ = (
        UniqueConstraint("osm_type", "osm_id", name="uq_station_osm_links_type_id"),
        Index("ix_station_osm_links_station_id", "station_id"),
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
    osm_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    osm_type: Mapped[str] = mapped_column(osm_element_type_enum, nullable=False)
    osm_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    osm_tags: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    last_synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    station: Mapped["FuelStation"] = relationship(
        "FuelStation",
        back_populates="station_osm_links",
    )

