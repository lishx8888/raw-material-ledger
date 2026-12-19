"""lot packaging mode

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("inventory_lots") as batch_op:
        batch_op.add_column(
            sa.Column("packaging_mode", sa.String(length=20), nullable=True)
        )
    op.execute(
        """
        UPDATE inventory_lots
        SET packaging_mode = (
            SELECT materials.material_type
            FROM materials
            WHERE materials.id = inventory_lots.material_id
        )
        WHERE packaging_mode IS NULL
        """
    )
    with op.batch_alter_table("inventory_lots") as batch_op:
        batch_op.alter_column(
            "packaging_mode",
            existing_type=sa.String(length=20),
            nullable=False,
        )
        batch_op.create_check_constraint(
            op.f("ck_inventory_lots_packaging_mode"),
            "packaging_mode IN ('FULL_PACKAGE', 'BULK')",
        )


def downgrade() -> None:
    with op.batch_alter_table("inventory_lots") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_inventory_lots_packaging_mode"), type_="check"
        )
        batch_op.drop_column("packaging_mode")
