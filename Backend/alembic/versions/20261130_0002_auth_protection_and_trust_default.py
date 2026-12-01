"""Update initial trust_score to 0.5, add submission rate-limit index, and restrict direct DB writes.

Revision ID: 20261130_0002
Revises: 20261130_0001
Create Date: 2026-11-30 14:25:00+00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "20261130_0002"
down_revision: Union[str, Sequence[str], None] = "20261130_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "profiles",
        "trust_score",
        existing_type=sa.Float(),
        server_default=sa.text("0.5"),
        existing_nullable=False,
    )

    op.create_index(
        "ix_fuel_stations_added_by_created_at",
        "fuel_stations",
        ["added_by", "created_at"],
        unique=False,
    )

    # Restrict direct PostgreSQL & Supabase PostgREST writes from anon/authenticated roles.
    # All application writes must route through the FastAPI backend.
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
            REVOKE INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public FROM anon;
          END IF;
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            REVOKE INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public FROM authenticated;
          END IF;
        END
        $$;
        """
    )

    # Allow authenticated users to read only their own profile via RLS (never update role/trust/ban)
    op.execute(
        """
        DO $$
        BEGIN
          IF NOT EXISTS (
            SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'profiles' AND policyname = 'profiles_self_read'
          ) THEN
            CREATE POLICY profiles_self_read ON public.profiles FOR SELECT USING (auth.uid() = id);
          END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS profiles_self_read ON public.profiles")
    op.drop_index("ix_fuel_stations_added_by_created_at", table_name="fuel_stations")
    op.alter_column(
        "profiles",
        "trust_score",
        existing_type=sa.Float(),
        server_default=sa.text("1.0"),
        existing_nullable=False,
    )

