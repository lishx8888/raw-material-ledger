"""packaging kind inner or outer

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("materials") as batch_op:
        batch_op.add_column(
            sa.Column("packaging_kind", sa.String(length=10), nullable=True)
        )
    op.execute(
        "UPDATE materials SET packaging_kind = 'OUTER' "
        "WHERE material_category = 'PACKAGING'"
    )
    with op.batch_alter_table("materials") as batch_op:
        batch_op.create_check_constraint(
            op.f("ck_materials_packaging_kind"),
            "packaging_kind IS NULL OR packaging_kind IN ('INNER', 'OUTER')",
        )


def downgrade() -> None:
    with op.batch_alter_table("materials") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_materials_packaging_kind"), type_="check"
        )
        batch_op.drop_column("packaging_kind")
