"""return weight override for packaging

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("return_orders") as batch_op:
        batch_op.add_column(
            sa.Column(
                "weight_overridden",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("return_orders") as batch_op:
        batch_op.drop_column("weight_overridden")
