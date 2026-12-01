"""Initial 9-table PostGIS schema, enums, RLS policies, and fuel_types seed data.

Revision ID: 20261130_0001
Revises:
Create Date: 2026-11-30 10:35:00+00:00
"""
from typing import Sequence, Union
from alembic import op
import geoalchemy2
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261130_0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enable required PostgreSQL extensions (Supabase installs PostGIS in extensions or public)
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    # Reusable PostgreSQL enum types
    user_role_enum = postgresql.ENUM("driver", "admin", name="user_role_enum", create_type=False)
    station_source_enum = postgresql.ENUM("osm", "community", "admin", name="station_source_enum", create_type=False)
    verification_status_enum = postgresql.ENUM(
        "pending", "verified", "under_review", "rejected", name="verification_status_enum", create_type=False
    )
    verification_method_enum = postgresql.ENUM(
        "community", "admin", "osm_match", "osm_import", name="verification_method_enum", create_type=False
    )
    fuel_availability_status_enum = postgresql.ENUM(
        "available", "unavailable", "unknown", name="fuel_availability_status_enum", create_type=False
    )
    report_availability_enum = postgresql.ENUM(
        "available", "unavailable", name="report_availability_enum", create_type=False
    )
    queue_status_enum = postgresql.ENUM(
        "none", "short", "medium", "long", "unknown", name="queue_status_enum", create_type=False
    )
    report_queue_status_enum = postgresql.ENUM(
        "none", "short", "medium", "long", name="report_queue_status_enum", create_type=False
    )
    confirmation_decision_enum = postgresql.ENUM(
        "confirm", "reject", name="confirmation_decision_enum", create_type=False
    )
    osm_element_type_enum = postgresql.ENUM(
        "node", "way", "relation", name="osm_element_type_enum", create_type=False
    )
    sync_trigger_type_enum = postgresql.ENUM(
        "scheduled", "manual", name="sync_trigger_type_enum", create_type=False
    )
    sync_status_enum = postgresql.ENUM(
        "running", "success", "partial", "failed", name="sync_status_enum", create_type=False
    )
    duplicate_status_enum = postgresql.ENUM(
        "pending", "merged", "dismissed", name="duplicate_status_enum", create_type=False
    )

    bind = op.get_bind()
    for enum_obj in (
        user_role_enum,
        station_source_enum,
        verification_status_enum,
        verification_method_enum,
        fuel_availability_status_enum,
        report_availability_enum,
        queue_status_enum,
        report_queue_status_enum,
        confirmation_decision_enum,
        osm_element_type_enum,
        sync_trigger_type_enum,
        sync_status_enum,
        duplicate_status_enum,
    ):
        enum_obj.create(bind, checkfirst=True)

    # 1. profiles
    op.create_table(
        "profiles",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=True),
        sa.Column("role", user_role_enum, server_default=sa.text("'driver'"), nullable=False),
        sa.Column("trust_score", sa.Float(), server_default=sa.text("1.0"), nullable=False),
        sa.Column("is_banned", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("trust_score >= 0.0 AND trust_score <= 1.0", name=op.f("ck_profiles_trust_score_range")),
        sa.ForeignKeyConstraint(["id"], ["auth.users.id"], name=op.f("fk_profiles_id_users"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_profiles")),
    )

    # 2. fuel_stations
    op.create_table(
        "fuel_stations",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=True),
        sa.Column("brand", sa.String(length=100), nullable=True),
        sa.Column(
            "location",
            geoalchemy2.types.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("source", station_source_enum, nullable=False),
        sa.Column(
            "verification_status",
            verification_status_enum,
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("verification_method", verification_method_enum, nullable=True),
        sa.Column("added_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["added_by"], ["profiles.id"], name=op.f("fk_fuel_stations_added_by_profiles"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["verified_by"], ["profiles.id"], name=op.f("fk_fuel_stations_verified_by_profiles"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fuel_stations")),
    )
    op.create_index("ix_fuel_stations_location_gist", "fuel_stations", ["location"], unique=False, postgresql_using="gist")
    op.create_index("ix_fuel_stations_verification_status", "fuel_stations", ["verification_status"], unique=False)
    op.create_index("ix_fuel_stations_is_active", "fuel_stations", ["is_active"], unique=False)
    op.create_index("ix_fuel_stations_source", "fuel_stations", ["source"], unique=False)
    op.create_index("ix_fuel_stations_added_by", "fuel_stations", ["added_by"], unique=False)

    # 3. fuel_types
    op.create_table(
        "fuel_types",
        sa.Column("id", sa.SmallInteger(), autoincrement=True, nullable=False),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fuel_types")),
        sa.UniqueConstraint("code", name=op.f("uq_fuel_types_code")),
    )

    # Seed initial fuel types: Benzine (petrol) and Nafta (diesel)
    op.execute(
        """
        INSERT INTO fuel_types (name, code)
        VALUES ('Benzine', 'petrol'), ('Nafta', 'diesel')
        ON CONFLICT (code) DO NOTHING
        """
    )

    # 4. station_fuels
    op.create_table(
        "station_fuels",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("fuel_type_id", sa.SmallInteger(), nullable=False),
        sa.Column(
            "current_status",
            fuel_availability_status_enum,
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
        sa.Column("queue_status", queue_status_enum, server_default=sa.text("'unknown'"), nullable=False),
        sa.Column("queue_length", sa.Integer(), nullable=True),
        sa.Column("waiting_minutes", sa.Integer(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("has_conflicting_reports", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("queue_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("queue_length IS NULL OR queue_length >= 0", name=op.f("ck_station_fuels_queue_length_nonnegative")),
        sa.CheckConstraint("waiting_minutes IS NULL OR waiting_minutes >= 0", name=op.f("ck_station_fuels_waiting_minutes_nonnegative")),
        sa.CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
            name=op.f("ck_station_fuels_confidence_score_range"),
        ),
        sa.ForeignKeyConstraint(["fuel_type_id"], ["fuel_types.id"], name=op.f("fk_station_fuels_fuel_type_id_fuel_types"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["station_id"], ["fuel_stations.id"], name=op.f("fk_station_fuels_station_id_fuel_stations"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_station_fuels")),
        sa.UniqueConstraint("station_id", "fuel_type_id", name="uq_station_fuels_station_fuel_type"),
    )
    op.create_index("ix_station_fuels_station_id", "station_fuels", ["station_id"], unique=False)
    op.create_index("ix_station_fuels_fuel_type_id", "station_fuels", ["fuel_type_id"], unique=False)
    op.create_index("ix_station_fuels_current_status", "station_fuels", ["current_status"], unique=False)

    # 5. fuel_reports
    op.create_table(
        "fuel_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("station_fuel_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("availability", report_availability_enum, nullable=True),
        sa.Column("queue_status", report_queue_status_enum, nullable=True),
        sa.Column("queue_length", sa.Integer(), nullable=True),
        sa.Column("waiting_minutes", sa.Integer(), nullable=True),
        sa.Column("is_valid", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "availability IS NOT NULL OR queue_status IS NOT NULL OR queue_length IS NOT NULL OR waiting_minutes IS NOT NULL",
            name=op.f("ck_fuel_reports_at_least_one_observation"),
        ),
        sa.CheckConstraint("queue_length IS NULL OR queue_length >= 0", name=op.f("ck_fuel_reports_queue_length_nonnegative")),
        sa.CheckConstraint("waiting_minutes IS NULL OR waiting_minutes >= 0", name=op.f("ck_fuel_reports_waiting_minutes_nonnegative")),
        sa.ForeignKeyConstraint(["station_fuel_id"], ["station_fuels.id"], name=op.f("fk_fuel_reports_station_fuel_id_station_fuels"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], name=op.f("fk_fuel_reports_user_id_profiles"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fuel_reports")),
    )
    op.create_index("ix_fuel_reports_station_fuel_id", "fuel_reports", ["station_fuel_id"], unique=False)
    op.create_index("ix_fuel_reports_user_id", "fuel_reports", ["user_id"], unique=False)
    op.create_index("ix_fuel_reports_created_at", "fuel_reports", ["created_at"], unique=False)
    op.create_index("ix_fuel_reports_station_fuel_created_at", "fuel_reports", ["station_fuel_id", "created_at"], unique=False)

    # 6. station_confirmations
    op.create_table(
        "station_confirmations",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("decision", confirmation_decision_enum, nullable=False),
        sa.Column("distance_meters", sa.Float(), nullable=True),
        sa.Column("gps_accuracy_meters", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("distance_meters IS NULL OR distance_meters >= 0.0", name=op.f("ck_station_confirmations_distance_meters_nonnegative")),
        sa.CheckConstraint("gps_accuracy_meters IS NULL OR gps_accuracy_meters >= 0.0", name=op.f("ck_station_confirmations_gps_accuracy_nonnegative")),
        sa.ForeignKeyConstraint(["station_id"], ["fuel_stations.id"], name=op.f("fk_station_confirmations_station_id_fuel_stations"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], name=op.f("fk_station_confirmations_user_id_profiles"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_station_confirmations")),
        sa.UniqueConstraint("station_id", "user_id", name="uq_station_confirmations_station_user"),
    )
    op.create_index("ix_station_confirmations_station_id", "station_confirmations", ["station_id"], unique=False)
    op.create_index("ix_station_confirmations_user_id", "station_confirmations", ["user_id"], unique=False)

    # 7. station_osm_links
    op.create_table(
        "station_osm_links",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("station_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("osm_id", sa.BigInteger(), nullable=False),
        sa.Column("osm_type", osm_element_type_enum, nullable=False),
        sa.Column("osm_version", sa.Integer(), nullable=True),
        sa.Column("osm_tags", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["station_id"], ["fuel_stations.id"], name=op.f("fk_station_osm_links_station_id_fuel_stations"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_station_osm_links")),
        sa.UniqueConstraint("osm_type", "osm_id", name="uq_station_osm_links_type_id"),
    )
    op.create_index("ix_station_osm_links_station_id", "station_osm_links", ["station_id"], unique=False)

    # 8. sync_logs
    op.create_table(
        "sync_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("trigger_type", sync_trigger_type_enum, nullable=False),
        sa.Column("status", sync_status_enum, server_default=sa.text("'running'"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_fetched", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_inserted", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_updated", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("total_skipped", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("duplicates_found", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("triggered_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.CheckConstraint("total_fetched >= 0", name=op.f("ck_sync_logs_total_fetched_nonnegative")),
        sa.CheckConstraint("total_inserted >= 0", name=op.f("ck_sync_logs_total_inserted_nonnegative")),
        sa.CheckConstraint("total_updated >= 0", name=op.f("ck_sync_logs_total_updated_nonnegative")),
        sa.CheckConstraint("total_skipped >= 0", name=op.f("ck_sync_logs_total_skipped_nonnegative")),
        sa.CheckConstraint("duplicates_found >= 0", name=op.f("ck_sync_logs_duplicates_found_nonnegative")),
        sa.ForeignKeyConstraint(["triggered_by"], ["profiles.id"], name=op.f("fk_sync_logs_triggered_by_profiles"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_logs")),
    )
    op.create_index("ix_sync_logs_status", "sync_logs", ["status"], unique=False)
    op.create_index("ix_sync_logs_started_at", "sync_logs", ["started_at"], unique=False)

    # 9. duplicate_candidates
    op.create_table(
        "duplicate_candidates",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("existing_station_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_station_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("osm_id", sa.BigInteger(), nullable=True),
        sa.Column("osm_type", osm_element_type_enum, nullable=True),
        sa.Column("candidate_name", sa.String(length=150), nullable=True),
        sa.Column("candidate_brand", sa.String(length=100), nullable=True),
        sa.Column(
            "candidate_location",
            geoalchemy2.types.Geography(geometry_type="POINT", srid=4326, spatial_index=False),
            nullable=False,
        ),
        sa.Column("distance_meters", sa.Float(), nullable=False),
        sa.Column("similarity_score", sa.Float(), nullable=True),
        sa.Column("status", duplicate_status_enum, server_default=sa.text("'pending'"), nullable=False),
        sa.Column("reviewed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "candidate_station_id IS NULL OR existing_station_id <> candidate_station_id",
            name=op.f("ck_duplicate_candidates_no_self_duplicate"),
        ),
        sa.CheckConstraint("distance_meters >= 0.0", name=op.f("ck_duplicate_candidates_distance_meters_nonnegative")),
        sa.CheckConstraint(
            "similarity_score IS NULL OR (similarity_score >= 0.0 AND similarity_score <= 1.0)",
            name=op.f("ck_duplicate_candidates_similarity_score_range"),
        ),
        sa.ForeignKeyConstraint(["candidate_station_id"], ["fuel_stations.id"], name=op.f("fk_duplicate_candidates_candidate_station_id_fuel_stations"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["existing_station_id"], ["fuel_stations.id"], name=op.f("fk_duplicate_candidates_existing_station_id_fuel_stations"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["profiles.id"], name=op.f("fk_duplicate_candidates_reviewed_by_profiles"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_duplicate_candidates")),
    )
    op.create_index("ix_duplicate_candidates_location_gist", "duplicate_candidates", ["candidate_location"], unique=False, postgresql_using="gist")
    op.create_index("ix_duplicate_candidates_status", "duplicate_candidates", ["status"], unique=False)
    op.create_index("ix_duplicate_candidates_existing_station_id", "duplicate_candidates", ["existing_station_id"], unique=False)
    op.create_index(
        "uq_duplicate_pending_station_pair",
        "duplicate_candidates",
        ["existing_station_id", "candidate_station_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending' AND candidate_station_id IS NOT NULL"),
    )
    op.create_index(
        "uq_duplicate_pending_osm",
        "duplicate_candidates",
        ["existing_station_id", "osm_type", "osm_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending' AND osm_id IS NOT NULL"),
    )

    # Enable Row Level Security (RLS) on all public tables so direct Supabase client access
    # is restricted; FastAPI backend connects with privileged role / service credentials.
    for tbl in (
        "profiles",
        "fuel_stations",
        "fuel_types",
        "station_fuels",
        "fuel_reports",
        "station_confirmations",
        "station_osm_links",
        "sync_logs",
        "duplicate_candidates",
    ):
        op.execute(f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY")

    # Public read-only policies for non-sensitive catalog & active verified station status
    op.execute(
        "CREATE POLICY fuel_types_public_read ON public.fuel_types FOR SELECT USING (is_active = true)"
    )
    op.execute(
        "CREATE POLICY fuel_stations_public_read ON public.fuel_stations FOR SELECT "
        "USING (is_active = true AND verification_status = 'verified')"
    )
    op.execute(
        "CREATE POLICY station_fuels_public_read ON public.station_fuels FOR SELECT USING (true)"
    )


def downgrade() -> None:
    for tbl in (
        "duplicate_candidates",
        "sync_logs",
        "station_osm_links",
        "station_confirmations",
        "fuel_reports",
        "station_fuels",
        "fuel_types",
        "fuel_stations",
        "profiles",
    ):
        op.drop_table(tbl)

    bind = op.get_bind()
    for enum_name in (
        "duplicate_status_enum",
        "sync_status_enum",
        "sync_trigger_type_enum",
        "osm_element_type_enum",
        "confirmation_decision_enum",
        "report_queue_status_enum",
        "queue_status_enum",
        "report_availability_enum",
        "fuel_availability_status_enum",
        "verification_method_enum",
        "verification_status_enum",
        "station_source_enum",
        "user_role_enum",
    ):
        postgresql.ENUM(name=enum_name).drop(bind, checkfirst=True)

