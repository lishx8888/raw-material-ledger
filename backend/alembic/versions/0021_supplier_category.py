"""supplier category raw or packaging

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.add_column(
            sa.Column(
                "supplier_category",
                sa.String(length=20),
                server_default="RAW",
                nullable=False,
            )
        )
    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.create_check_constraint(
            op.f("ck_suppliers_supplier_category"),
            "supplier_category IN ('RAW', 'PACKAGING')",
        )


def downgrade() -> None:
    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_suppliers_supplier_category"), type_="check"
        )
        batch_op.drop_column("supplier_category")
