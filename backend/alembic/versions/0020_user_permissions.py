"""expanded roles and user custom permissions

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


OLD_ROLES = (
    "role IN ('ADMIN', 'WAREHOUSE', 'SAMPLER', 'PRODUCTION', 'VIEWER')"
)
NEW_ROLES = (
    "role IN ('ADMIN', 'MASTER_DATA', 'WAREHOUSE', 'RECEIVER', "
    "'RETURN_CLERK', 'SAMPLER', 'PRODUCTION', 'AUDITOR', 'VIEWER')"
)


def upgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("custom_permissions", sa.JSON(), nullable=True))
        batch_op.drop_constraint(op.f("ck_users_user_role"), type_="check")
    with op.batch_alter_table("users") as batch_op:
        batch_op.create_check_constraint(op.f("ck_users_user_role"), NEW_ROLES)


def downgrade() -> None:
    op.execute(
        "UPDATE users SET role = 'WAREHOUSE' "
        "WHERE role IN ('RECEIVER', 'RETURN_CLERK')"
    )
    op.execute(
        "UPDATE users SET role = 'VIEWER' "
        "WHERE role IN ('MASTER_DATA', 'AUDITOR')"
    )
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint(op.f("ck_users_user_role"), type_="check")
    with op.batch_alter_table("users") as batch_op:
        batch_op.create_check_constraint(op.f("ck_users_user_role"), OLD_ROLES)
        batch_op.drop_column("custom_permissions")
