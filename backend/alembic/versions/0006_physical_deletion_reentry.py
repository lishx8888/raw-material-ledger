"""physical deletion with pending downstream re-entry

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("inventory_lots") as batch_op:
        batch_op.alter_column(
            "inbound_order_id", existing_type=sa.Integer(), nullable=True
        )
        batch_op.add_column(sa.Column("pending_order_no", sa.String(length=64)))
    with op.batch_alter_table("inventory_packages") as batch_op:
        batch_op.add_column(
            sa.Column("is_retired", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    with op.batch_alter_table("sample_records") as batch_op:
        batch_op.add_column(
            sa.Column(
                "pending_reentry", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )
    with op.batch_alter_table("issue_orders") as batch_op:
        batch_op.add_column(
            sa.Column(
                "pending_reentry", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )
    with op.batch_alter_table("return_orders") as batch_op:
        batch_op.add_column(sa.Column("material_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "pending_reentry", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )
        batch_op.add_column(sa.Column("issue_snapshot", sa.Text()))
        batch_op.alter_column("issue_order_id", existing_type=sa.Integer(), nullable=True)
        batch_op.create_foreign_key(
            op.f("fk_return_orders_material_id_materials"),
            "materials",
            ["material_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    op.execute(
        """
        UPDATE return_orders
        SET material_id = (
            SELECT issue_orders.material_id
            FROM issue_orders
            WHERE issue_orders.id = return_orders.issue_order_id
        )
        WHERE material_id IS NULL
        """
    )
    with op.batch_alter_table("return_orders") as batch_op:
        batch_op.alter_column("material_id", existing_type=sa.Integer(), nullable=False)
    op.create_index(
        op.f("ix_return_orders_material_id"), "return_orders", ["material_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_return_orders_material_id"), table_name="return_orders")
    with op.batch_alter_table("return_orders") as batch_op:
        batch_op.drop_constraint(
            op.f("fk_return_orders_material_id_materials"), type_="foreignkey"
        )
        batch_op.alter_column(
            "issue_order_id", existing_type=sa.Integer(), nullable=False
        )
        batch_op.drop_column("issue_snapshot")
        batch_op.drop_column("pending_reentry")
        batch_op.drop_column("material_id")
    with op.batch_alter_table("issue_orders") as batch_op:
        batch_op.drop_column("pending_reentry")
    with op.batch_alter_table("sample_records") as batch_op:
        batch_op.drop_column("pending_reentry")
    with op.batch_alter_table("inventory_packages") as batch_op:
        batch_op.drop_column("is_retired")
    with op.batch_alter_table("inventory_lots") as batch_op:
        batch_op.drop_column("pending_order_no")
        batch_op.alter_column(
            "inbound_order_id", existing_type=sa.Integer(), nullable=False
        )
