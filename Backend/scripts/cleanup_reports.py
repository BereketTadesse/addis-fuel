#!/usr/bin/env python3
"""Scheduled cleanup script to purge fuel_reports older than report_retention_days (default 30)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import settings
from app.db import close_db, init_db, session_scope
from app.services.protection import cleanup_old_fuel_reports


def main() -> None:
    init_db()
    try:
        with session_scope() as db:
            deleted = cleanup_old_fuel_reports(db, settings.report_retention_days)
        print(json.dumps({"deleted_reports": deleted, "retention_days": settings.report_retention_days}))
    finally:
        close_db()


if __name__ == "__main__":
    main()

