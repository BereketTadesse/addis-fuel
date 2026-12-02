import logging
import time
from collections.abc import Generator
from contextlib import contextmanager
from sqlalchemy import Column, Engine, MetaData, Table, create_engine, event
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from app.config import settings

logger = logging.getLogger("addis_fuel.db")

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# Reference-only stub for Supabase's managed auth.users table so FKs resolve
# without Alembic attempting to create, alter, or drop auth schema tables.
auth_users_table = Table(
    "users",
    Base.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    schema="auth",
    info={"supabase_managed": True},
)

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _attach_slow_query_listener(engine: Engine) -> None:
    @event.listens_for(engine, "before_cursor_execute")
    def _before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        conn.info.setdefault("query_start_time", []).append(time.monotonic())

    @event.listens_for(engine, "after_cursor_execute")
    def _after_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        starts = conn.info.get("query_start_time")
        if not starts:
            return
        elapsed_ms = (time.monotonic() - starts.pop()) * 1000.0
        if elapsed_ms >= settings.slow_query_threshold_ms:
            snippet = " ".join(statement.split())[:160]
            logger.warning("slow_query elapsed_ms=%.1f sql=%s", elapsed_ms, snippet)


def init_db() -> None:
    global _engine, _SessionLocal
    if _engine is None and settings.database_url:
        connect_args: dict = {"connect_timeout": settings.db_connect_timeout_seconds}
        # Supabase Transaction Pooler (port 6543 / PgBouncer) does not support psycopg3 prepared statements
        if settings.db_transaction_pooler or ":6543/" in settings.database_url:
            connect_args["prepare_threshold"] = None

        _engine = create_engine(
            normalize_database_url(settings.database_url),
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout_seconds,
            pool_recycle=settings.db_pool_recycle_seconds,
            connect_args=connect_args,
        )
        _attach_slow_query_listener(_engine)
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)


def close_db() -> None:
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
        _engine = None
        _SessionLocal = None


def get_db() -> Generator[Session, None, None]:
    if _SessionLocal is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    db = _SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    if _SessionLocal is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    db = _SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
