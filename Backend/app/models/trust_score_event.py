import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base
from app.models.enums import trust_event_reason_enum, trust_reference_type_enum

if TYPE_CHECKING:
    from app.models.profile import Profile


class TrustScoreEvent(Base):
    __tablename__ = "trust_score_events"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_trust_score_events_event_key"),
        CheckConstraint(
            "previous_score >= 0.0000 AND previous_score <= 1.0000",
            name="previous_score_range",
        ),
        CheckConstraint(
            "new_score >= 0.0000 AND new_score <= 1.0000",
            name="new_score_range",
        ),
        Index("ix_trust_score_events_user_id", "user_id"),
        Index("ix_trust_score_events_user_created_at", "user_id", "created_at"),
        Index("ix_trust_score_events_reason", "reason"),
        Index("ix_trust_score_events_reference", "reference_type", "reference_id"),
        Index(
            "uq_trust_score_events_reversal_once",
            "reversal_of_event_id",
            unique=True,
            postgresql_where=text("reversal_of_event_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    previous_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    new_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    score_change: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False)
    reason: Mapped[str] = mapped_column(trust_event_reason_enum, nullable=False)
    reference_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reference_type: Mapped[str] = mapped_column(trust_reference_type_enum, nullable=False)
    event_key: Mapped[str] = mapped_column(String(180), nullable=False)
    evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    performed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    reversal_of_event_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("trust_score_events.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped["Profile"] = relationship(
        "Profile",
        foreign_keys=[user_id],
        back_populates="trust_score_events",
    )
    performed_by_profile: Mapped["Profile | None"] = relationship(
        "Profile",
        foreign_keys=[performed_by],
    )

