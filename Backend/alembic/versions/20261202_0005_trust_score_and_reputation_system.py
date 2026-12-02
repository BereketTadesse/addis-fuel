"""Add trust_score_events table and extend profiles and fuel_reports for reputation system.

Revision ID: 20261202_0005
Revises: 20261201_0004
Create Date: 2026-12-02 11:05:00+00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261202_0005"
down_revision: Union[str, Sequence[str], None] = "20261201_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    report_validation_enum = postgresql.ENUM(
        "pending", "corroborated", "invalidated", "inconclusive",
        name="report_validation_status_enum",
        create_type=False,
    )
    trust_event_reason_enum = postgresql.ENUM(
        "fuel_report_corroborated",
        "queue_report_corroborated",
        "station_verified",
        "station_confirmation_validated",
        "false_report",
        "fake_station",
        "deliberate_manipulation",
        "admin_adjustment",
        "reward_reversal",
        name="trust_event_reason_enum",
        create_type=False,
    )
    trust_reference_type_enum = postgresql.ENUM(
        "fuel_report",
        "fuel_station",
        "station_confirmation",
        "manual",
        "trust_score_event",
        name="trust_reference_type_enum",
        create_type=False,
    )

    report_validation_enum.create(op.get_bind(), checkfirst=True)
    trust_event_reason_enum.create(op.get_bind(), checkfirst=True)
    trust_reference_type_enum.create(op.get_bind(), checkfirst=True)

    # Extend profiles (existing trust_score values are preserved)
    op.add_column("profiles", sa.Column("total_reports", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.add_column("profiles", sa.Column("validated_reports", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.add_column("profiles", sa.Column("invalidated_reports", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.add_column("profiles", sa.Column("verified_stations_added", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.add_column("profiles", sa.Column("successful_confirmations", sa.Integer(), nullable=False, server_default=sa.text("0")))
    op.add_column("profiles", sa.Column("last_trust_update_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("profiles", sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True))

    op.create_check_constraint("ck_profiles_total_reports_nonnegative", "profiles", "total_reports >= 0")
    op.create_check_constraint("ck_profiles_validated_reports_nonnegative", "profiles", "validated_reports >= 0")
    op.create_check_constraint("ck_profiles_invalidated_reports_nonnegative", "profiles", "invalidated_reports >= 0")
    op.create_check_constraint("ck_profiles_verified_stations_added_nonnegative", "profiles", "verified_stations_added >= 0")
    op.create_check_constraint("ck_profiles_successful_confirmations_nonnegative", "profiles", "successful_confirmations >= 0")

    # Extend fuel_reports
    op.add_column(
        "fuel_reports",
        sa.Column("validation_status", report_validation_enum, nullable=False, server_default=sa.text("'pending'")),
    )
    op.add_column(
        "fuel_reports",
        sa.Column("queue_validation_status", report_validation_enum, nullable=False, server_default=sa.text("'pending'")),
    )
    op.add_column("fuel_reports", sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "fuel_reports",
        sa.Column("trust_score_at_submission", sa.Float(), nullable=False, server_default=sa.text("0.5")),
    )
    # "Confirm current status" taps: count as corroboration for others but never earn a reward themselves
    op.add_column(
        "fuel_reports",
        sa.Column("is_confirmation", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    # Create trust_score_events table (10th custom table)
    op.create_table(
        "trust_score_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("new_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("score_change", sa.Numeric(6, 4), nullable=False),
        sa.Column("reason", trust_event_reason_enum, nullable=False),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reference_type", trust_reference_type_enum, nullable=False),
        sa.Column("event_key", sa.String(length=180), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("performed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("profiles.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reversal_of_event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("trust_score_events.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_key", name="uq_trust_score_events_event_key"),
        sa.CheckConstraint("previous_score >= 0.0000 AND previous_score <= 1.0000", name="ck_trust_score_events_previous_score_range"),
        sa.CheckConstraint("new_score >= 0.0000 AND new_score <= 1.0000", name="ck_trust_score_events_new_score_range"),
    )
    op.create_index("ix_trust_score_events_user_id", "trust_score_events", ["user_id"])
    op.create_index("ix_trust_score_events_user_created_at", "trust_score_events", ["user_id", "created_at"])
    op.create_index("ix_trust_score_events_reason", "trust_score_events", ["reason"])
    op.create_index("ix_trust_score_events_reference", "trust_score_events", ["reference_type", "reference_id"])
    op.create_index(
        "uq_trust_score_events_reversal_once",
        "trust_score_events",
        ["reversal_of_event_id"],
        unique=True,
        postgresql_where=sa.text("reversal_of_event_id IS NOT NULL"),
    )

    # Lock trust_score_events away from the Supabase Data API (anon key is public in the frontend).
    # Supabase default privileges grant new public tables to anon/authenticated, so revoke everything
    # and enable RLS with no policies; only the backend's database role can read or write it.
    op.execute("ALTER TABLE public.trust_score_events ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.trust_score_events FROM anon;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.trust_score_events FROM authenticated;
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.drop_index("uq_trust_score_events_reversal_once", table_name="trust_score_events")
    op.drop_index("ix_trust_score_events_reference", table_name="trust_score_events")
    op.drop_index("ix_trust_score_events_reason", table_name="trust_score_events")
    op.drop_index("ix_trust_score_events_user_created_at", table_name="trust_score_events")
    op.drop_index("ix_trust_score_events_user_id", table_name="trust_score_events")
    op.drop_table("trust_score_events")

    op.drop_column("fuel_reports", "is_confirmation")
    op.drop_column("fuel_reports", "trust_score_at_submission")
    op.drop_column("fuel_reports", "evaluated_at")
    op.drop_column("fuel_reports", "queue_validation_status")
    op.drop_column("fuel_reports", "validation_status")

    op.drop_constraint("ck_profiles_successful_confirmations_nonnegative", "profiles", type_="check")
    op.drop_constraint("ck_profiles_verified_stations_added_nonnegative", "profiles", type_="check")
    op.drop_constraint("ck_profiles_invalidated_reports_nonnegative", "profiles", type_="check")
    op.drop_constraint("ck_profiles_validated_reports_nonnegative", "profiles", type_="check")
    op.drop_constraint("ck_profiles_total_reports_nonnegative", "profiles", type_="check")

    op.drop_column("profiles", "last_active_at")
    op.drop_column("profiles", "last_trust_update_at")
    op.drop_column("profiles", "successful_confirmations")
    op.drop_column("profiles", "verified_stations_added")
    op.drop_column("profiles", "invalidated_reports")
    op.drop_column("profiles", "validated_reports")
    op.drop_column("profiles", "total_reports")

    sa.Enum(name="trust_reference_type_enum").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="trust_event_reason_enum").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="report_validation_status_enum").drop(op.get_bind(), checkfirst=True)

