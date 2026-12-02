from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from app.config import settings
from app.models import AuditLog, FuelReport, FuelStation, Profile, TrustScoreEvent
from app.logging_config import recent_errors
from app.services.cache_service import public_cache
from app.services.rate_limit import rate_limiter

MONITORED_TABLES = (
    "fuel_stations",
    "station_fuels",
    "fuel_reports",
    "profiles",
    "trust_score_events",
    "audit_logs",
    "station_confirmations",
    "station_osm_links",
    "sync_logs",
    "duplicate_candidates",
    "fuel_types",
)


def get_db_storage_monitoring(db: Session) -> dict:
    """Return cached (5 min) PostgreSQL storage, table/index sizes, row counts, and connection stats."""

    def _load() -> dict:
        now = datetime.now(timezone.utc)
        retention_cutoff = now - timedelta(days=settings.report_retention_days)

        db_size_bytes = 0
        try:
            db_size_bytes = int(db.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0)
        except Exception:
            db_size_bytes = 0

        table_sizes: list[dict] = []
        for tbl in MONITORED_TABLES:
            try:
                row = db.execute(
                    text(
                        "SELECT pg_total_relation_size(:tbl) AS total_bytes, "
                        "pg_indexes_size(:tbl) AS index_bytes"
                    ),
                    {"tbl": f"public.{tbl}"},
                ).first()
                if row:
                    table_sizes.append(
                        {
                            "table": tbl,
                            "total_bytes": int(row.total_bytes or 0),
                            "index_bytes": int(row.index_bytes or 0),
                        }
                    )
            except Exception:
                continue

        active_connections = None
        try:
            active_connections = int(
                db.execute(
                    text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
                ).scalar()
                or 0
            )
        except Exception:
            active_connections = None

        reports_total = db.scalar(select(func.count(FuelReport.id))) or 0
        reports_expired_retention = (
            db.scalar(
                select(func.count(FuelReport.id)).where(FuelReport.created_at < retention_cutoff)
            )
            or 0
        )
        trust_events_total = db.scalar(select(func.count(TrustScoreEvent.id))) or 0
        audit_logs_total = db.scalar(select(func.count(AuditLog.id))) or 0
        stations_total = db.scalar(select(func.count(FuelStation.id))) or 0
        profiles_total = db.scalar(select(func.count(Profile.id))) or 0

        return {
            "measured_at": now.isoformat(),
            "cache_ttl_seconds": settings.cache_db_stats_ttl_seconds,
            "database_size_bytes": db_size_bytes,
            "database_size_mb": round(db_size_bytes / (1024 * 1024), 2),
            "active_connections": active_connections,
            "table_sizes": table_sizes,
            "row_counts": {
                "fuel_stations": int(stations_total),
                "profiles": int(profiles_total),
                "fuel_reports": int(reports_total),
                "fuel_reports_pending_cleanup": int(reports_expired_retention),
                "trust_score_events": int(trust_events_total),
                "audit_logs": int(audit_logs_total),
            },
            "retention_policy": {
                "report_retention_days": settings.report_retention_days,
                "sync_log_retention_days": settings.sync_log_retention_days,
                "audit_retention_days": settings.audit_retention_days,
            },
            "cache_stats": public_cache.stats(),
            "note": (
                "PostgreSQL storage and connection counts reflect database-level measurements. "
                "Check the Supabase Dashboard for overall project plan quotas and egress limits."
            ),
        }

    stats = public_cache.get_or_set(
        "admin:db_monitoring", settings.cache_db_stats_ttl_seconds, _load
    )
    # Recent warnings/errors come from this worker's in-memory buffer (not the 5-minute cache)
    return {
        **stats,
        "recent_errors": recent_errors.snapshot()[:20],
        "rate_limiter_tracked_subjects": rate_limiter.tracked_keys(),
    }

