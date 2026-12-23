"""supplier address contact and business license

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.add_column(sa.Column("address", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("contact", sa.String(length=128), nullable=True))
        batch_op.add_column(
            sa.Column("license_file_name", sa.String(length=255), nullable=True)
        )
        batch_op.add_column(
            sa.Column("license_stored_name", sa.String(length=255), nullable=True)
        )
        batch_op.add_column(
            sa.Column("license_content_type", sa.String(length=100), nullable=True)
        )
        batch_op.add_column(sa.Column("license_size", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("suppliers") as batch_op:
        batch_op.drop_column("license_size")
        batch_op.drop_column("license_content_type")
        batch_op.drop_column("license_stored_name")
        batch_op.drop_column("license_file_name")
        batch_op.drop_column("contact")
        batch_op.drop_column("address")
