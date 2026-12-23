"""cleanup unused orphan lots

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-21
"""

from collections.abc import Sequence

from alembic import op


revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ORPHAN_FILTER = """
    inbound_order_id IS NULL
    AND NOT EXISTS (SELECT 1 FROM sample_records s WHERE s.lot_id = inventory_lots.id)
    AND NOT EXISTS (
        SELECT 1 FROM inventory_transactions t WHERE t.lot_id = inventory_lots.id
    )
    AND NOT EXISTS (
        SELECT 1 FROM inventory_transaction_packages tp
        WHERE tp.lot_id = inventory_lots.id
    )
    AND NOT EXISTS (
        SELECT 1 FROM return_orders r WHERE r.lot_id = inventory_lots.id
    )
"""


def upgrade() -> None:
    op.execute(
        f"""
        DELETE FROM inventory_packages
        WHERE lot_id IN (
            SELECT id FROM inventory_lots
            WHERE {ORPHAN_FILTER}
        )
        """
    )
    op.execute(
        f"""
        DELETE FROM inventory_lots
        WHERE {ORPHAN_FILTER}
          AND NOT EXISTS (
              SELECT 1 FROM inventory_packages p
              WHERE p.lot_id = inventory_lots.id
          )
        """
    )


def downgrade() -> None:
    pass
