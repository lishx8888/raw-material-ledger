"""employee directory and actual operator fields

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "employees",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("employee_no", sa.String(length=50), nullable=True),
        sa.Column("hire_date", sa.Date(), nullable=False),
        sa.Column("leave_date", sa.Date(), nullable=True),
        sa.Column("remark", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(name)) > 0", name=op.f("ck_employees_name_not_blank")
        ),
        sa.CheckConstraint(
            "leave_date IS NULL OR leave_date >= hire_date",
            name=op.f("ck_employees_valid_employment_period"),
        ),
        sa.UniqueConstraint("employee_no", name=op.f("uq_employees_employee_no")),
    )
    op.create_table(
        "operation_operator_defaults",
        sa.Column("operation_type", sa.String(length=30), primary_key=True),
        sa.Column("employee_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "operation_type IN ('INBOUND', 'SAMPLE', 'ISSUE', 'RETURN', 'EXPIRE', 'INITIAL_STOCK')",
            name=op.f("ck_operation_operator_defaults_operation_type_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name=op.f("fk_operation_operator_defaults_employee_id_employees"),
            ondelete="SET NULL",
        ),
    )
    for table in ("inbound_orders", "sample_records", "return_orders", "inventory_transactions"):
        with op.batch_alter_table(table) as batch_op:
            batch_op.add_column(
                sa.Column("operator_employee_id", sa.Integer(), nullable=True)
            )
            batch_op.add_column(sa.Column("recorder_name", sa.String(length=100), nullable=True))
            batch_op.create_foreign_key(
                op.f(f"fk_{table}_operator_employee_id_employees"),
                "employees",
                ["operator_employee_id"],
                ["id"],
                ondelete="RESTRICT",
            )
    with op.batch_alter_table("issue_orders") as batch_op:
        batch_op.alter_column(
            "applicant_id", existing_type=sa.Integer(), nullable=True
        )
        batch_op.add_column(
            sa.Column("applicant_employee_id", sa.Integer(), nullable=True)
        )
        batch_op.create_foreign_key(
            op.f("fk_issue_orders_applicant_employee_id_employees"),
            "employees",
            ["applicant_employee_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    for table in ("inbound_orders", "sample_records", "return_orders", "inventory_transactions"):
        op.execute(
            f"UPDATE {table} SET recorder_name = operator_name WHERE recorder_name IS NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("issue_orders") as batch_op:
        batch_op.drop_constraint(
            op.f("fk_issue_orders_applicant_employee_id_employees"), type_="foreignkey"
        )
        batch_op.drop_column("applicant_employee_id")
        batch_op.alter_column(
            "applicant_id", existing_type=sa.Integer(), nullable=False
        )
    for table in ("inbound_orders", "sample_records", "return_orders", "inventory_transactions"):
        with op.batch_alter_table(table) as batch_op:
            batch_op.drop_constraint(
                op.f(f"fk_{table}_operator_employee_id_employees"), type_="foreignkey"
            )
            batch_op.drop_column("recorder_name")
            batch_op.drop_column("operator_employee_id")
    op.drop_table("operation_operator_defaults")
    op.drop_table("employees")
