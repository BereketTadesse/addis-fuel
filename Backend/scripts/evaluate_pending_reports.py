"""Scheduled job to evaluate pending fuel/queue reports and mark expired ones inconclusive."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import close_db, init_db, session_scope
from app.services.report_validation_service import evaluate_pending_reports_batch


def main() -> None:
    init_db()
    try:
        with session_scope() as db:
            summary = evaluate_pending_reports_batch(db)
        print(json.dumps(summary, indent=2))
    finally:
        close_db()


if __name__ == "__main__":
    main()
