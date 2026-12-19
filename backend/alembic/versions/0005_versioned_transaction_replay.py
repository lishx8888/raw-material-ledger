"""versioned inventory transactions and replay runs

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "replay_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["material_id"],
            ["materials.id"],
            name=op.f("fk_replay_runs_material_id_materials"),
            ondelete="RESTRICT",
        ),
    )
    op.create_index(
        op.f("ix_replay_runs_material_id"), "replay_runs", ["material_id"]
    )
    with op.batch_alter_table("inventory_transactions") as batch_op:
        batch_op.drop_constraint("uq_inventory_transactions_transaction_no", type_="unique")
        batch_op.drop_constraint("uq_inventory_transactions_request_id", type_="unique")
        batch_op.add_column(
            sa.Column("root_transaction_id", sa.Integer(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("version_no", sa.Integer(), server_default="1", nullable=False)
        )
        batch_op.add_column(
            sa.Column("is_current", sa.Boolean(), server_default=sa.true(), nullable=False)
        )
        batch_op.add_column(sa.Column("replay_run_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("event_data", sa.Text(), nullable=True))
        batch_op.create_foreign_key(
            "fk_inventory_transactions_replay_run_id_replay_runs",
            "replay_runs",
            ["replay_run_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_unique_constraint(
            "uq_transaction_version", ["root_transaction_id", "version_no"]
        )
        batch_op.create_check_constraint(
            "version_no_positive", "version_no > 0"
        )
    op.execute("UPDATE inventory_transactions SET root_transaction_id = id")
    op.create_index(
        op.f("ix_inventory_transactions_root_transaction_id"),
        "inventory_transactions",
        ["root_transaction_id"],
    )
    op.create_index(
        op.f("ix_inventory_transactions_is_current"),
        "inventory_transactions",
        ["is_current"],
    )
    op.create_index(
        op.f("ix_inventory_transactions_replay_run_id"),
        "inventory_transactions",
        ["replay_run_id"],
    )
    op.create_index(
        "ix_inventory_transactions_current_material",
        "inventory_transactions",
        ["material_id", "is_current"],
    )
    op.create_index(
        "uq_inventory_transactions_current_no",
        "inventory_transactions",
        ["transaction_no"],
        unique=True,
        sqlite_where=sa.text("is_current = 1"),
        postgresql_where=sa.text("is_current"),
    )
    op.create_index(
        "uq_inventory_transactions_current_request",
        "inventory_transactions",
        ["request_id"],
        unique=True,
        sqlite_where=sa.text("is_current = 1"),
        postgresql_where=sa.text("is_current"),
    )


def downgrade() -> None:
    op.drop_index("uq_inventory_transactions_current_request", table_name="inventory_transactions")
    op.drop_index("uq_inventory_transactions_current_no", table_name="inventory_transactions")
    op.drop_index("ix_inventory_transactions_current_material", table_name="inventory_transactions")
    op.drop_index(op.f("ix_inventory_transactions_replay_run_id"), table_name="inventory_transactions")
    op.drop_index(op.f("ix_inventory_transactions_is_current"), table_name="inventory_transactions")
    op.drop_index(op.f("ix_inventory_transactions_root_transaction_id"), table_name="inventory_transactions")
    op.execute(
        """
        DELETE FROM inventory_transaction_packages
        WHERE transaction_id IN (
            SELECT id FROM inventory_transactions WHERE version_no > 1
        )
        """
    )
    op.execute("DELETE FROM inventory_transactions WHERE version_no > 1")
    op.execute(
        """
        DELETE FROM inventory_transaction_packages
        WHERE transaction_id IN (
            SELECT id FROM inventory_transactions WHERE is_current = 0
        )
        """
    )
    op.execute("DELETE FROM inventory_transactions WHERE is_current = 0")
    with op.batch_alter_table("inventory_transactions") as batch_op:
        batch_op.drop_constraint("ck_inventory_transactions_version_no_positive", type_="check")
        batch_op.drop_constraint("uq_transaction_version", type_="unique")
        batch_op.drop_constraint(
            "fk_inventory_transactions_replay_run_id_replay_runs", type_="foreignkey"
        )
        batch_op.drop_column("event_data")
        batch_op.drop_column("replay_run_id")
        batch_op.drop_column("is_current")
        batch_op.drop_column("version_no")
        batch_op.drop_column("root_transaction_id")
        batch_op.create_unique_constraint(
            "uq_inventory_transactions_request_id", ["request_id"]
        )
        batch_op.create_unique_constraint(
            "uq_inventory_transactions_transaction_no", ["transaction_no"]
        )
    op.drop_index(op.f("ix_replay_runs_material_id"), table_name="replay_runs")
    op.drop_table("replay_runs")
