"""Scheduled bounded-batch database maintenance: report/log retention & pending report evaluation."""
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import delete, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.db import close_db, init_db, session_scope
from app.logging_config import configure_logging
from app.models import FuelReport, SyncLog
from app.services.audit_service import cleanup_old_audit_logs
from app.services.report_validation_service import evaluate_pending_reports_batch

logger = logging.getLogger("addis_fuel.maintenance")


def delete_reports_in_batches(db, *, retention_days: int, batch_size: int = 500) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    total_deleted = 0
    while True:
        ids = list(
            db.scalars(
                select(FuelReport.id).where(FuelReport.created_at < cutoff).limit(batch_size)
            ).all()
        )
        if not ids:
            break
        res = db.execute(delete(FuelReport).where(FuelReport.id.in_(ids)))
        total_deleted += int(res.rowcount or 0)
        # Commit each batch so locks and WAL stay small on the free tier
        db.commit()
        if len(ids) < batch_size:
            break
    return total_deleted


def cleanup_old_sync_logs(db, *, retention_days: int) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    res = db.execute(delete(SyncLog).where(SyncLog.started_at < cutoff))
    return int(res.rowcount or 0)


def run_maintenance() -> dict:
    configure_logging()
    init_db()
    with session_scope() as db:
        deleted_reports = delete_reports_in_batches(
            db, retention_days=settings.report_retention_days
        )
        deleted_sync_logs = cleanup_old_sync_logs(
            db, retention_days=settings.sync_log_retention_days
        )
        deleted_audit_logs = cleanup_old_audit_logs(
            db, retention_days=settings.audit_retention_days
        )
        eval_summary = evaluate_pending_reports_batch(db)
    summary = {
        "deleted_reports": deleted_reports,
        "deleted_sync_logs": deleted_sync_logs,
        "deleted_audit_logs": deleted_audit_logs,
        "evaluation": eval_summary,
    }
    logger.info("maintenance_completed summary=%s", json.dumps(summary))
    return summary


if __name__ == "__main__":
    try:
        print(json.dumps(run_maintenance(), indent=2))
    finally:
        close_db()

