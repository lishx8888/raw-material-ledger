"""add issue and return request fingerprints

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "issue_orders", sa.Column("request_fingerprint", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "return_orders", sa.Column("request_fingerprint", sa.String(length=64), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("return_orders", "request_fingerprint")
    op.drop_column("issue_orders", "request_fingerprint")
