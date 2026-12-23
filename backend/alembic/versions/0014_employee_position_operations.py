"""employee position and responsible operations

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("employees") as batch_op:
        batch_op.add_column(
            sa.Column("position", sa.String(length=100), nullable=True)
        )
    op.create_table(
        "employee_operations",
        sa.Column("employee_id", sa.Integer(), nullable=False),
        sa.Column("operation_type", sa.String(length=30), nullable=False),
        sa.CheckConstraint(
            "operation_type IN ('INBOUND', 'SAMPLE', 'ISSUE', 'RETURN', 'EXPIRE', 'INITIAL_STOCK')",
            name=op.f("ck_employee_operations_employee_operation_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name=op.f("fk_employee_operations_employee_id_employees"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "employee_id", "operation_type", name=op.f("pk_employee_operations")
        ),
    )
    op.execute(
        """
        INSERT INTO employee_operations (employee_id, operation_type)
        SELECT employee_id, operation_type
        FROM operation_operator_defaults
        WHERE employee_id IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_table("employee_operations")
    with op.batch_alter_table("employees") as batch_op:
        batch_op.drop_column("position")
