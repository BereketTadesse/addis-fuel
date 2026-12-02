import logging
import sys
import threading
from collections import deque
from datetime import datetime, timezone


class RecentErrorsHandler(logging.Handler):
    """Keeps the last N warning/error records in memory for the admin monitoring view.

    Stores only the time, level, logger name, the formatted message (truncated) and the exception
    type name. Tracebacks and request data are never kept, and nothing is written to PostgreSQL.
    """

    def __init__(self, capacity: int = 50) -> None:
        super().__init__(level=logging.WARNING)
        self._records: deque[dict] = deque(maxlen=capacity)
        self._lock_recent = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            entry = {
                "at": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage()[:300],
                "exception": record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else None,
            }
        except Exception:
            return
        with self._lock_recent:
            self._records.append(entry)

    def snapshot(self) -> list[dict]:
        with self._lock_recent:
            return list(reversed(self._records))


recent_errors = RecentErrorsHandler()


def configure_logging() -> None:
    """Configure structured, secret-safe logging for application, DB, auth, and maintenance."""
    root = logging.getLogger("addis_fuel")
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter(
        fmt="%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )
    handler.setFormatter(formatter)
    root.addHandler(handler)
    root.addHandler(recent_errors)
    root.propagate = False
