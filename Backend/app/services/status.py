import math
from datetime import datetime, timezone
from typing import Any


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_fuel_status(reports: list[dict[str, Any]], now: datetime | None = None) -> dict[str, Any]:
    """Compute weighted fuel availability & queue estimate from the last 4 hours."""
    if now is None:
        now = datetime.now(timezone.utc)

    weights = {"available": 0.0, "queue": 0.0, "empty": 0.0}
    newest_dt: datetime | None = None
    newest_report: dict[str, Any] | None = None
    active_count = 0

    for rep in reports:
        created_at: datetime = rep["created_at"]
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)

        if newest_dt is None or created_at > newest_dt:
            newest_dt = created_at
            newest_report = rep

        age_min = max(0.0, (now - created_at).total_seconds() / 60.0)
        weight = 1.0 if age_min < 30 else 0.6 if age_min < 90 else 0.3 if age_min < 240 else 0.0
        if weight == 0.0:
            continue

        if not rep["is_available"]:
            bucket = "empty"
        elif rep["queue_level"] == "long":
            bucket = "queue"
        else:
            bucket = "available"

        weights[bucket] += weight
        active_count += 1

    total = sum(weights.values())
    if total == 0.0:
        return {
            "status": "unknown",
            "conflict": False,
            "faded": False,
            "queue_level": None,
            "estimated_vehicles": None,
            "estimated_wait_minutes": None,
            "newest_report_at": newest_dt,
            "report_count": 0,
        }

    top = max(weights, key=lambda k: weights[k])
    newest_age = (now - newest_dt).total_seconds() / 60.0 if newest_dt else 0.0

    return {
        "status": top,
        "conflict": (weights[top] / total) <= 0.6,
        "faded": 90.0 <= newest_age < 240.0,
        "queue_level": newest_report["queue_level"] if newest_report else None,
        "estimated_vehicles": newest_report.get("estimated_vehicles") if newest_report else None,
        "estimated_wait_minutes": newest_report.get("estimated_wait_minutes") if newest_report else None,
        "newest_report_at": newest_dt,
        "report_count": active_count,
    }

