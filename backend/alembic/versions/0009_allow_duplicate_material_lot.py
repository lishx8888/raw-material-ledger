"""allow duplicate material lot numbers

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("inventory_lots") as batch_op:
        batch_op.drop_constraint("uq_inventory_lots_material_lot", type_="unique")
        batch_op.create_index(
            "ix_inventory_lots_material_lot", ["material_id", "lot_number"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("inventory_lots") as batch_op:
        batch_op.drop_index("ix_inventory_lots_material_lot")
        batch_op.create_unique_constraint(
            "uq_inventory_lots_material_lot", ["material_id", "lot_number"]
        )
