from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo
from app.config import settings


@lru_cache(maxsize=4)
def _zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def local_day_start(now: datetime | None = None) -> datetime:
    """Start of the current calendar day in APP_TIMEZONE, returned as an aware UTC datetime.

    Daily limits and caps reset at local midnight rather than at UTC midnight.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    local_now = now.astimezone(_zone(settings.app_timezone))
    local_midnight = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    return local_midnight.astimezone(timezone.utc)
