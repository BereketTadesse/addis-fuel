"""Allow deleting users who have reports, and record the actor type on audit logs.

Revision ID: 20261208_0008
Revises: 20261202_0007
Create Date: 2026-12-08 09:00:00+00:00

- fuel_reports.user_id: ON DELETE RESTRICT -> SET NULL (and nullable). profiles.id cascades from
  auth.users, so RESTRICT made deleting any Supabase user who had ever reported fail. Reports are
  kept, anonymised, so station status history is not lost.
- audit_logs.actor_type: 'admin' (JWT admin), 'api_key' (X-Admin-Key) or 'system' (scripts), so
  key-based actions are no longer indistinguishable from background jobs.
"""
from typing import Sequence, Union
import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0008"
down_revision: Union[str, Sequence[str], None] = "20261202_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FK_NAME = "fk_fuel_reports_user_id_profiles"


def upgrade() -> None:
    op.drop_constraint(FK_NAME, "fuel_reports", type_="foreignkey")
    op.alter_column("fuel_reports", "user_id", existing_type=sa.dialects.postgresql.UUID(as_uuid=True), nullable=True)
    op.create_foreign_key(
        FK_NAME, "fuel_reports", "profiles", ["user_id"], ["id"], ondelete="SET NULL"
    )

    op.add_column("audit_logs", sa.Column("actor_type", sa.String(length=20), nullable=True))
    op.execute(
        "UPDATE audit_logs SET actor_type = CASE WHEN admin_id IS NULL THEN 'system' ELSE 'admin' END"
    )


def downgrade() -> None:
    op.drop_column("audit_logs", "actor_type")

    op.drop_constraint(FK_NAME, "fuel_reports", type_="foreignkey")
    # Rows anonymised by a user deletion cannot satisfy NOT NULL again; remove them first.
    op.execute("DELETE FROM fuel_reports WHERE user_id IS NULL")
    op.alter_column("fuel_reports", "user_id", existing_type=sa.dialects.postgresql.UUID(as_uuid=True), nullable=False)
    op.create_foreign_key(
        FK_NAME, "fuel_reports", "profiles", ["user_id"], ["id"], ondelete="RESTRICT"
    )
