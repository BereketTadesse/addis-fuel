#!/usr/bin/env python3
"""Reusable OpenStreetMap -> Supabase PostgreSQL fuel station synchronization script.

Usage:
  cd Backend && source .venv/bin/activate
  python scripts/import_osm_stations.py             # manual trigger
  python scripts/import_osm_stations.py --scheduled # scheduled cron trigger
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import close_db, init_db
from app.models import SyncTriggerType
from app.services.osm_import import run_osm_import


async def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronize Addis Ababa fuel stations from OSM.")
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="Record sync_logs trigger_type as 'scheduled' instead of 'manual'.",
    )
    args = parser.parse_args()
    trigger = SyncTriggerType.SCHEDULED.value if args.scheduled else SyncTriggerType.MANUAL.value

    init_db()
    try:
        summary = await run_osm_import(trigger_type=trigger)
        print(json.dumps(summary, indent=2))
    finally:
        close_db()


if __name__ == "__main__":
    asyncio.run(main())
