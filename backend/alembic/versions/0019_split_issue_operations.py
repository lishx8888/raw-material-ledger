"""split issue operation by material category

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD_TYPES = "('INBOUND', 'SAMPLE', 'ISSUE', 'RETURN', 'EXPIRE', 'INITIAL_STOCK')"
NEW_TYPES = (
    "('INBOUND', 'SAMPLE', 'ISSUE_RAW', 'ISSUE_INNER', 'ISSUE_OUTER', "
    "'RETURN', 'EXPIRE', 'INITIAL_STOCK')"
)
ISSUE_TYPES = ("ISSUE_RAW", "ISSUE_INNER", "ISSUE_OUTER")


def upgrade() -> None:
    with op.batch_alter_table("employee_operations") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_employee_operations_employee_operation_type_valid"),
            type_="check",
        )
    for issue_type in ISSUE_TYPES:
        op.execute(
            f"""
            INSERT INTO employee_operations (employee_id, operation_type)
            SELECT employee_id, '{issue_type}'
            FROM employee_operations
            WHERE operation_type = 'ISSUE'
            ON CONFLICT DO NOTHING
            """
        )
    op.execute("DELETE FROM employee_operations WHERE operation_type = 'ISSUE'")
    with op.batch_alter_table("employee_operations") as batch_op:
        batch_op.create_check_constraint(
            op.f("ck_employee_operations_employee_operation_type_valid"),
            f"operation_type IN {NEW_TYPES}",
        )

    with op.batch_alter_table("operation_operator_defaults") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_operation_operator_defaults_operation_type_valid"),
            type_="check",
        )
    for issue_type in ISSUE_TYPES:
        op.execute(
            f"""
            INSERT INTO operation_operator_defaults (operation_type, employee_id)
            SELECT '{issue_type}', employee_id
            FROM operation_operator_defaults
            WHERE operation_type = 'ISSUE' AND employee_id IS NOT NULL
            ON CONFLICT DO NOTHING
            """
        )
    op.execute("DELETE FROM operation_operator_defaults WHERE operation_type = 'ISSUE'")
    with op.batch_alter_table("operation_operator_defaults") as batch_op:
        batch_op.create_check_constraint(
            op.f("ck_operation_operator_defaults_operation_type_valid"),
            f"operation_type IN {NEW_TYPES}",
        )


def downgrade() -> None:
    with op.batch_alter_table("employee_operations") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_employee_operations_employee_operation_type_valid"),
            type_="check",
        )
    op.execute(
        """
        INSERT INTO employee_operations (employee_id, operation_type)
        SELECT employee_id, 'ISSUE'
        FROM employee_operations
        WHERE operation_type IN ('ISSUE_RAW', 'ISSUE_INNER', 'ISSUE_OUTER')
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        "DELETE FROM employee_operations WHERE operation_type IN "
        "('ISSUE_RAW', 'ISSUE_INNER', 'ISSUE_OUTER')"
    )
    with op.batch_alter_table("employee_operations") as batch_op:
        batch_op.create_check_constraint(
            op.f("ck_employee_operations_employee_operation_type_valid"),
            f"operation_type IN {OLD_TYPES}",
        )

    with op.batch_alter_table("operation_operator_defaults") as batch_op:
        batch_op.drop_constraint(
            op.f("ck_operation_operator_defaults_operation_type_valid"),
            type_="check",
        )
    op.execute(
        """
        INSERT INTO operation_operator_defaults (operation_type, employee_id)
        SELECT 'ISSUE', employee_id
        FROM operation_operator_defaults
        WHERE operation_type = 'ISSUE_RAW' AND employee_id IS NOT NULL
        ON CONFLICT DO NOTHING
        """
    )
    op.execute(
        "DELETE FROM operation_operator_defaults WHERE operation_type IN "
        "('ISSUE_RAW', 'ISSUE_INNER', 'ISSUE_OUTER')"
    )
    with op.batch_alter_table("operation_operator_defaults") as batch_op:
        batch_op.create_check_constraint(
            op.f("ck_operation_operator_defaults_operation_type_valid"),
            f"operation_type IN {OLD_TYPES}",
        )
