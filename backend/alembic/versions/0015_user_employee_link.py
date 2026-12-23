"""link login users to employees

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("employee_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            op.f("fk_users_employee_id_employees"),
            "employees",
            ["employee_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_unique_constraint(
            op.f("uq_users_employee_id"), ["employee_id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint(op.f("uq_users_employee_id"), type_="unique")
        batch_op.drop_constraint(
            op.f("fk_users_employee_id_employees"), type_="foreignkey"
        )
        batch_op.drop_column("employee_id")
