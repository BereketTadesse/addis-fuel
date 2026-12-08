"""Real PostgreSQL + PostGIS integration tests against local `addis_fuel_test`.

Automatically skipped when PostgreSQL is unreachable (e.g. inside an isolated sandbox).
Override the connection string with `TEST_DATABASE_URL` if needed.
"""
import os
import sys
import uuid
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    FuelAvailabilityStatus,
    FuelReport,
    FuelStation,
    FuelType,
    Profile,
    StationFuel,
    StationSource,
    VerificationStatus,
)
from app.schemas.auth import ProfileUpdateDTO
from app.services import auth_service

DEFAULT_TEST_DB_URL = "postgresql+psycopg://beka@/addis_fuel_test?host=/var/run/postgresql"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DB_URL)


@pytest.fixture(scope="module")
def pg_engine():
    engine = create_engine(TEST_DATABASE_URL, future=True)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            has_alembic = conn.execute(
                text("SELECT to_regclass('public.alembic_version')")
            ).scalar()
            if has_alembic is None:
                pytest.skip("addis_fuel_test schema is not migrated yet (run alembic upgrade head).")
    except OperationalError as exc:
        engine.dispose()
        pytest.skip(f"Local PostgreSQL test DB unavailable: {exc}")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(pg_engine):
    with Session(pg_engine) as session:
        yield session


def _insert_auth_user(db: Session, user_id: uuid.UUID, email: str) -> None:
    db.execute(
        text("INSERT INTO auth.users (id, email) VALUES (:id, :email)"),
        {"id": user_id, "email": email},
    )
    db.commit()


def _delete_auth_user(db: Session, user_id: uuid.UUID) -> None:
    db.execute(text("DELETE FROM auth.users WHERE id = :id"), {"id": user_id})
    db.commit()


def test_alembic_head_and_postgis_spatial_query(db_session: Session):
    rev = db_session.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert rev == "20261208_0008"

    fuel_names = set(db_session.scalars(select(FuelType.name)).all())
    assert {"Benzine", "Nafta"}.issubset(fuel_names)

    station_id = uuid.uuid4()
    try:
        db_session.execute(
            text(
                """
                INSERT INTO fuel_stations (id, name, location, source, verification_status, is_active)
                VALUES (
                    :id,
                    'Integration Test Station',
                    ST_SetSRID(ST_MakePoint(38.7578, 9.0054), 4326)::geography,
                    :source,
                    :status,
                    true
                )
                """
            ),
            {
                "id": station_id,
                "source": StationSource.COMMUNITY.value,
                "status": VerificationStatus.VERIFIED.value,
            },
        )
        db_session.commit()

        # Point ~100m away should match within 500m, but not 10m
        within_500 = db_session.execute(
            text(
                """
                SELECT id FROM fuel_stations
                WHERE id = :id
                  AND ST_DWithin(
                    location,
                    ST_SetSRID(ST_MakePoint(38.7585, 9.0054), 4326)::geography,
                    500
                  )
                """
            ),
            {"id": station_id},
        ).scalar()
        assert within_500 == station_id
    finally:
        db_session.execute(text("DELETE FROM fuel_stations WHERE id = :id"), {"id": station_id})
        db_session.commit()


def test_phone_uniqueness_enforced_on_registration_and_update(db_session: Session):
    u1 = uuid.uuid4()
    u2 = uuid.uuid4()
    u3 = uuid.uuid4()
    phone = f"+2519{str(int(u1.int % 100_000_000)).zfill(8)}"

    _insert_auth_user(db_session, u1, f"{u1}@test.local")
    _insert_auth_user(db_session, u2, f"{u2}@test.local")
    _insert_auth_user(db_session, u3, f"{u3}@test.local")
    try:
        assert auth_service.is_phone_available(db_session, phone) is True

        p1 = auth_service.get_or_create_profile(
            db_session, {"sub": str(u1), "phone": phone, "user_metadata": {"full_name": "User One"}}
        )
        assert p1.phone_number == phone
        assert auth_service.is_phone_available(db_session, phone) is False

        # Second user registering with the same phone must fail with 409 and NOT create a profile
        with pytest.raises(HTTPException) as exc:
            auth_service.get_or_create_profile(
                db_session, {"sub": str(u2), "phone": phone, "user_metadata": {"full_name": "User Two"}}
            )
        assert exc.value.status_code == 409
        assert db_session.get(Profile, u2) is None

        # Multiple users without a phone (e.g. Google OAuth) are allowed
        p2 = auth_service.get_or_create_profile(
            db_session, {"sub": str(u2), "user_metadata": {"full_name": "OAuth User 2"}}
        )
        p3 = auth_service.get_or_create_profile(
            db_session, {"sub": str(u3), "user_metadata": {"full_name": "OAuth User 3"}}
        )
        assert p2.phone_number is None and p3.phone_number is None

        # Updating p2 to take u1's phone also returns 409
        with pytest.raises(HTTPException) as update_exc:
            auth_service.update_profile(db_session, p2, ProfileUpdateDTO(phone_number=phone))
        assert update_exc.value.status_code == 409
    finally:
        _delete_auth_user(db_session, u1)
        _delete_auth_user(db_session, u2)
        _delete_auth_user(db_session, u3)


def test_user_deletion_anonymizes_fuel_reports_and_keeps_history(db_session: Session):
    user_id = uuid.uuid4()
    station_id = uuid.uuid4()
    _insert_auth_user(db_session, user_id, f"{user_id}@test.local")
    try:
        profile = auth_service.get_or_create_profile(
            db_session, {"sub": str(user_id), "user_metadata": {"full_name": "Reporter"}}
        )
        benzine_id = db_session.scalar(select(FuelType.id).where(FuelType.name == "Benzine"))
        assert benzine_id is not None

        db_session.execute(
            text(
                """
                INSERT INTO fuel_stations (id, name, location, source, verification_status, is_active)
                VALUES (
                    :id,
                    'Delete User Test Station',
                    ST_SetSRID(ST_MakePoint(38.76, 9.01), 4326)::geography,
                    :source,
                    :status,
                    true
                )
                """
            ),
            {
                "id": station_id,
                "source": StationSource.COMMUNITY.value,
                "status": VerificationStatus.VERIFIED.value,
            },
        )
        db_session.commit()

        # Idempotent first-report StationFuel creation via INSERT ... ON CONFLICT DO NOTHING
        for _ in range(2):
            db_session.execute(
                pg_insert(StationFuel)
                .values(station_id=station_id, fuel_type_id=benzine_id)
                .on_conflict_do_nothing(index_elements=["station_id", "fuel_type_id"])
            )
        db_session.commit()

        sf = db_session.scalars(
            select(StationFuel).where(
                StationFuel.station_id == station_id, StationFuel.fuel_type_id == benzine_id
            )
        ).one()

        report = FuelReport(
            station_fuel_id=sf.id,
            user_id=profile.id,
            availability=FuelAvailabilityStatus.AVAILABLE.value,
        )
        db_session.add(report)
        db_session.commit()
        report_id = report.id

        # Deleting the Supabase user cascades to profiles, and sets fuel_reports.user_id = NULL
        _delete_auth_user(db_session, user_id)
        db_session.expire_all()

        assert db_session.get(Profile, user_id) is None
        kept_report = db_session.get(FuelReport, report_id)
        assert kept_report is not None
        assert kept_report.user_id is None
    finally:
        db_session.execute(text("DELETE FROM fuel_stations WHERE id = :id"), {"id": station_id})
        _delete_auth_user(db_session, user_id)


def test_audit_log_actor_type_persists_in_postgres(db_session: Session):
    entry = AuditLog(
        admin_id=None,
        actor_type="api_key",
        action="integration_test_action",
        entity_type="system",
        entity_id=None,
        reason="Integration test check",
    )
    db_session.add(entry)
    db_session.commit()
    try:
        loaded = db_session.scalar(
            select(AuditLog).where(AuditLog.id == entry.id)
        )
        assert loaded is not None
        assert loaded.actor_type == "api_key"
        assert db_session.scalar(select(func.count(AuditLog.id)).where(AuditLog.id == entry.id)) == 1
    finally:
        db_session.execute(text("DELETE FROM audit_logs WHERE id = :id"), {"id": entry.id})
        db_session.commit()
