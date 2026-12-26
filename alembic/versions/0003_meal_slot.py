"""meal slot: a test user's fixed clock and the slot each turn gave the model (Spec 005)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-26

Both columns are nullable, so existing rows need nothing; downgrade drops them.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SLOTS = "'late night', 'breakfast', 'lunch', 'snacks', 'dinner'"


def upgrade() -> None:
    op.add_column("users", sa.Column("fixed_clock", sa.Time(), nullable=True))
    op.add_column("turns", sa.Column("meal_slot", sa.String(), nullable=True))
    op.create_check_constraint(
        "turns_meal_slot", "turns", f"meal_slot IS NULL OR meal_slot IN ({SLOTS})"
    )


def downgrade() -> None:
    op.drop_constraint("turns_meal_slot", "turns", type_="check")
    op.drop_column("turns", "meal_slot")
    op.drop_column("users", "fixed_clock")
