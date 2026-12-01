"""Add unique phone_number column to profiles table.

Revision ID: 20261201_0003
Revises: 20261130_0002
Create Date: 2026-12-01 14:45:00+00:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "20261201_0003"
down_revision: Union[str, Sequence[str], None] = "20261130_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("profiles", sa.Column("phone_number", sa.String(length=20), nullable=True))
    op.create_index(
        "uq_profiles_phone_number",
        "profiles",
        ["phone_number"],
        unique=True,
        postgresql_where=sa.text("phone_number IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_profiles_phone_number", table_name="profiles")
    op.drop_column("profiles", "phone_number")

