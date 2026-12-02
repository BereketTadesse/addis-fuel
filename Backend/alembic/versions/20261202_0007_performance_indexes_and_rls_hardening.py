"""Tune fuel_reports indexes and lock down remaining custom tables (RLS + revoke on audit_logs).

Revision ID: 20261202_0007
Revises: 20261202_0006
Create Date: 2026-12-02 15:30:00+00:00

Index changes (fuel_reports is the only table that grows quickly):
- add   ix_fuel_reports_user_created_at (user_id, created_at): serves every per-user rate-limit and
        daily-cap query on report submission.
- drop  ix_fuel_reports_user_id: its column is the leading column of the new composite index.
- drop  ix_fuel_reports_station_fuel_id: already covered by ix_fuel_reports_station_fuel_created_at.
Other tables hold a few hundred rows, so extra composite indexes there would only add write cost.
"""
from typing import Sequence, Union
from alembic import op

revision: str = "20261202_0007"
down_revision: Union[str, Sequence[str], None] = "20261202_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RLS_TABLES = (
    "fuel_stations",
    "fuel_types",
    "station_fuels",
    "fuel_reports",
    "station_confirmations",
    "station_osm_links",
    "sync_logs",
    "duplicate_candidates",
    "audit_logs",
)


def upgrade() -> None:
    op.create_index(
        "ix_fuel_reports_user_created_at",
        "fuel_reports",
        ["user_id", "created_at"],
    )
    op.drop_index("ix_fuel_reports_user_id", table_name="fuel_reports")
    op.drop_index("ix_fuel_reports_station_fuel_id", table_name="fuel_reports")

    # RLS on every custom public table (a no-op where 0001/0005 already enabled it). audit_logs was
    # created in 0006 without it, so this is what closes it to the Supabase Data API.
    for tbl in RLS_TABLES:
        op.execute(f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE ALL ON TABLE public.audit_logs FROM anon;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE ALL ON TABLE public.audit_logs FROM authenticated;
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.create_index("ix_fuel_reports_station_fuel_id", "fuel_reports", ["station_fuel_id"])
    op.create_index("ix_fuel_reports_user_id", "fuel_reports", ["user_id"])
    op.drop_index("ix_fuel_reports_user_created_at", table_name="fuel_reports")
