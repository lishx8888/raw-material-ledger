"""add material and fingerprint to inventory transactions

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "inventory_transactions", sa.Column("material_id", sa.Integer(), nullable=True)
    )
    op.add_column(
        "inventory_transactions",
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
    )
    op.execute(
        """
        UPDATE inventory_transactions
        SET material_id = (
            SELECT inventory_lots.material_id
            FROM inventory_lots
            WHERE inventory_lots.id = inventory_transactions.lot_id
        )
        WHERE material_id IS NULL AND lot_id IS NOT NULL
        """
    )
    op.execute(
        """
        UPDATE inventory_transactions
        SET material_id = (
            SELECT issue_orders.material_id
            FROM issue_orders
            WHERE issue_orders.id = inventory_transactions.issue_order_id
        )
        WHERE material_id IS NULL AND issue_order_id IS NOT NULL
        """
    )
    missing = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM inventory_transactions WHERE material_id IS NULL")
    )
    if missing:
        raise RuntimeError("存在无法回填原料的历史库存流水")

    with op.batch_alter_table("inventory_transactions") as batch_op:
        batch_op.alter_column("material_id", existing_type=sa.Integer(), nullable=False)
        batch_op.create_foreign_key(
            "fk_inventory_transactions_material_id_materials",
            "materials",
            ["material_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.create_index(
        op.f("ix_inventory_transactions_material_id"),
        "inventory_transactions",
        ["material_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_inventory_transactions_material_id"), table_name="inventory_transactions"
    )
    with op.batch_alter_table("inventory_transactions") as batch_op:
        batch_op.drop_constraint(
            "fk_inventory_transactions_material_id_materials", type_="foreignkey"
        )
        batch_op.drop_column("material_id")
        batch_op.drop_column("request_fingerprint")
