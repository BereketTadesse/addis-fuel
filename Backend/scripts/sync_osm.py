#!/usr/bin/env python3
"""Standalone runner for the daily GitHub Actions OSM -> Supabase PostgreSQL sync."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import close_db, init_db
from app.services.osm_sync import run_osm_sync


async def main() -> None:
    init_db()
    try:
        result = await run_osm_sync(trigger_type="cron")
        print(json.dumps(result, indent=2))
    finally:
        close_db()


if __name__ == "__main__":
    asyncio.run(main())
