"""business edit audit log

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "business_edit_logs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("entity_type", sa.String(length=20), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("operator_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(length=100), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("before_data", sa.Text(), nullable=True),
        sa.Column("after_data", sa.Text(), nullable=True),
        sa.Column("replay_run_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(trim(request_id)) > 0", name="edit_request_id_not_blank"
        ),
        sa.CheckConstraint("length(trim(reason)) > 0", name="edit_reason_not_blank"),
        sa.CheckConstraint(
            "length(trim(entity_type)) > 0", name="edit_entity_type_not_blank"
        ),
        sa.ForeignKeyConstraint(
            ["material_id"], ["materials.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["operator_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["replay_run_id"], ["replay_runs.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("request_id", name="uq_business_edit_logs_request_id"),
    )
    op.create_index(
        op.f("ix_business_edit_logs_entity_id"),
        "business_edit_logs",
        ["entity_id"],
    )
    op.create_index(
        op.f("ix_business_edit_logs_material_id"),
        "business_edit_logs",
        ["material_id"],
    )
    op.create_index(
        op.f("ix_business_edit_logs_replay_run_id"),
        "business_edit_logs",
        ["replay_run_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_business_edit_logs_replay_run_id"), table_name="business_edit_logs"
    )
    op.drop_index(
        op.f("ix_business_edit_logs_material_id"), table_name="business_edit_logs"
    )
    op.drop_index(
        op.f("ix_business_edit_logs_entity_id"), table_name="business_edit_logs"
    )
    op.drop_table("business_edit_logs")
