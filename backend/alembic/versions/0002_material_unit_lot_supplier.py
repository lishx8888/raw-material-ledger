"""add material unit and inbound sampling metadata

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "materials",
        sa.Column("unit", sa.String(length=16), server_default="kg", nullable=False),
    )
    op.add_column("inventory_lots", sa.Column("supplier", sa.String(length=128), nullable=True))
    op.add_column(
        "inbound_orders", sa.Column("request_fingerprint", sa.String(length=64), nullable=True)
    )
    op.add_column(
        "sample_records", sa.Column("request_fingerprint", sa.String(length=64), nullable=True)
    )
    op.execute(
        """
        UPDATE inventory_lots
        SET supplier = (
            SELECT materials.supplier
            FROM materials
            WHERE materials.id = inventory_lots.material_id
        )
        WHERE supplier IS NULL
        """
    )


def downgrade() -> None:
    op.drop_column("sample_records", "request_fingerprint")
    op.drop_column("inbound_orders", "request_fingerprint")
    op.drop_column("inventory_lots", "supplier")
    op.drop_column("materials", "unit")
