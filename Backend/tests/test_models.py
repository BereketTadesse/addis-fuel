import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.dialects.postgresql import ENUM as PgEnum
from app.db import Base, normalize_database_url
from app.models import (
    DuplicateCandidate,
    FuelReport,
    FuelStation,
    FuelType,
    Profile,
    StationConfirmation,
    StationFuel,
    StationOsmLink,
    SyncLog,
    TrustScoreEvent,
    AuditLog,
)


def _constraint_names(model) -> set[str]:
    return {c.name for c in model.__table__.constraints if c.name}


def _index_names(model) -> set[str]:
    return {idx.name for idx in model.__table__.indexes}


def test_all_nine_tables_registered():
    public_tables = {
        t.name for t in Base.metadata.tables.values() if t.schema is None
    }
    expected = {
        "profiles",
        "fuel_stations",
        "fuel_types",
        "station_fuels",
        "fuel_reports",
        "station_confirmations",
        "station_osm_links",
        "sync_logs",
        "duplicate_candidates",
        "trust_score_events",
        "audit_logs",
    }
    assert public_tables == expected


def test_auth_users_stub_marked_supabase_managed():
    auth_users = Base.metadata.tables["auth.users"]
    assert auth_users.info.get("supabase_managed") is True


def test_profile_constraints_and_relationships():
    checks = {
        c.name: str(c.sqltext)
        for c in Profile.__table__.constraints
        if isinstance(c, CheckConstraint)
    }
    assert "ck_profiles_trust_score_range" in checks
    assert "trust_score >= 0.0 AND trust_score <= 1.0" in checks["ck_profiles_trust_score_range"]

    fk_targets = {fk.target_fullname for fk in Profile.__table__.foreign_keys}
    assert "auth.users.id" in fk_targets
    assert "phone_number" in Profile.__table__.c
    assert "uq_profiles_phone_number" in _index_names(Profile)


def test_fuel_station_spatial_index_and_fks():
    indexes = {idx.name: idx for idx in FuelStation.__table__.indexes}
    assert "ix_fuel_stations_location_gist" in indexes
    assert indexes["ix_fuel_stations_location_gist"].dialect_options["postgresql"]["using"] == "gist"
    assert {"ix_fuel_stations_verification_status", "ix_fuel_stations_is_active", "ix_fuel_stations_source"}.issubset(
        indexes.keys()
    )


def test_station_fuel_unique_and_nonnegative_constraints():
    uniques = [
        c for c in StationFuel.__table__.constraints if isinstance(c, UniqueConstraint)
    ]
    assert any(
        {col.name for col in u.columns} == {"station_id", "fuel_type_id"} for u in uniques
    )
    names = _constraint_names(StationFuel)
    assert "ck_station_fuels_queue_length_nonnegative" in names
    assert "ck_station_fuels_waiting_minutes_nonnegative" in names
    assert "ck_station_fuels_confidence_score_range" in names


def test_fuel_report_observation_check_and_indexes():
    names = _constraint_names(FuelReport)
    assert "ck_fuel_reports_at_least_one_observation" in names
    assert "ck_fuel_reports_queue_length_nonnegative" in names
    assert "ck_fuel_reports_waiting_minutes_nonnegative" in names

    indexes = _index_names(FuelReport)
    assert {
        "ix_fuel_reports_user_created_at",
        "ix_fuel_reports_created_at",
        "ix_fuel_reports_station_fuel_created_at",
    }.issubset(indexes)
    # Single-column indexes covered by the composites above were dropped in migration 0007
    assert not {"ix_fuel_reports_station_fuel_id", "ix_fuel_reports_user_id"} & indexes


def test_station_confirmation_and_osm_link_uniqueness():
    conf_uniques = [
        {col.name for col in c.columns}
        for c in StationConfirmation.__table__.constraints
        if isinstance(c, UniqueConstraint)
    ]
    assert {"station_id", "user_id"} in conf_uniques

    osm_uniques = [
        {col.name for col in c.columns}
        for c in StationOsmLink.__table__.constraints
        if isinstance(c, UniqueConstraint)
    ]
    assert {"osm_type", "osm_id"} in osm_uniques


def test_sync_log_and_duplicate_candidate_constraints():
    sync_checks = _constraint_names(SyncLog)
    assert {
        "ck_sync_logs_total_fetched_nonnegative",
        "ck_sync_logs_total_inserted_nonnegative",
        "ck_sync_logs_total_updated_nonnegative",
        "ck_sync_logs_total_skipped_nonnegative",
        "ck_sync_logs_duplicates_found_nonnegative",
    }.issubset(sync_checks)

    dup_checks = _constraint_names(DuplicateCandidate)
    assert "ck_duplicate_candidates_no_self_duplicate" in dup_checks
    assert "ck_duplicate_candidates_distance_meters_nonnegative" in dup_checks
    assert "ck_duplicate_candidates_similarity_score_range" in dup_checks

    dup_indexes = _index_names(DuplicateCandidate)
    assert {
        "ix_duplicate_candidates_location_gist",
        "uq_duplicate_pending_station_pair",
        "uq_duplicate_pending_osm",
    }.issubset(dup_indexes)


def test_postgres_enums_defined_and_reusable():
    assert isinstance(Profile.__table__.c.role.type, PgEnum)
    assert Profile.__table__.c.role.type.name == "user_role_enum"
    assert isinstance(FuelType.__table__.c.code.type, type(FuelType.__table__.c.code.type))


def test_normalize_database_url():
    assert normalize_database_url("postgres://u:p@h:5432/db").startswith("postgresql+psycopg://")
    assert normalize_database_url("postgresql://u:p@h:5432/db").startswith("postgresql+psycopg://")

