import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base
from app.models.enums import SyncStatus, sync_status_enum, sync_trigger_type_enum

if TYPE_CHECKING:
    from app.models.profile import Profile


class SyncLog(Base):
    __tablename__ = "sync_logs"
    __table_args__ = (
        CheckConstraint("total_fetched >= 0", name="total_fetched_nonnegative"),
        CheckConstraint("total_inserted >= 0", name="total_inserted_nonnegative"),
        CheckConstraint("total_updated >= 0", name="total_updated_nonnegative"),
        CheckConstraint("total_skipped >= 0", name="total_skipped_nonnegative"),
        CheckConstraint("duplicates_found >= 0", name="duplicates_found_nonnegative"),
        Index("ix_sync_logs_status", "status"),
        Index("ix_sync_logs_started_at", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    trigger_type: Mapped[str] = mapped_column(sync_trigger_type_enum, nullable=False)
    status: Mapped[str] = mapped_column(
        sync_status_enum,
        nullable=False,
        default=SyncStatus.RUNNING.value,
        server_default=text("'running'"),
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_fetched: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    total_inserted: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    total_updated: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    total_skipped: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    duplicates_found: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    triggered_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )

    triggered_by_profile: Mapped["Profile | None"] = relationship(
        "Profile",
        back_populates="triggered_syncs",
    )

