"""initial core schema

Revision ID: 0001
Revises:
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def enum_type(name: str, *values: str, length: int = 20) -> sa.Enum:
    return sa.Enum(
        *values,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=length,
    )


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("full_name", sa.String(length=100), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "role",
            enum_type("user_role", "ADMIN", "WAREHOUSE", "SAMPLER", "PRODUCTION", "VIEWER"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(trim(username)) >= 3", name=op.f("ck_users_username_length")),
        sa.UniqueConstraint("username", name=op.f("uq_users_username")),
    )

    op.create_table(
        "system_configs",
        sa.Column("key", sa.String(length=100), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("updated_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["users.id"], name=op.f("fk_system_configs_updated_by_id_users"), ondelete="SET NULL"
        ),
    )

    op.create_table(
        "materials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column(
            "material_type",
            enum_type("material_type", "FULL_PACKAGE", "BULK"),
            nullable=False,
        ),
        sa.Column("default_package_weight", sa.Numeric(14, 3), nullable=True),
        sa.Column("specification", sa.String(length=255), nullable=True),
        sa.Column("supplier", sa.String(length=128), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "default_package_weight IS NULL OR default_package_weight > 0",
            name=op.f("ck_materials_default_package_weight_positive"),
        ),
        sa.CheckConstraint("length(trim(code)) > 0", name=op.f("ck_materials_code_not_blank")),
        sa.UniqueConstraint("code", name=op.f("uq_materials_code")),
    )

    op.create_table(
        "inbound_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_no", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column(
            "status",
            enum_type("inbound_status", "PENDING_SAMPLE", "COMPLETED"),
            server_default="PENDING_SAMPLE",
            nullable=False,
        ),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("operator_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(length=100), nullable=False),
        sa.Column("remark", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("length(trim(order_no)) > 0", name=op.f("ck_inbound_orders_order_no_not_blank")),
        sa.CheckConstraint("length(trim(request_id)) > 0", name=op.f("ck_inbound_orders_request_id_not_blank")),
        sa.ForeignKeyConstraint(
            ["operator_id"], ["users.id"], name=op.f("fk_inbound_orders_operator_id_users"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("order_no", name=op.f("uq_inbound_orders_order_no")),
        sa.UniqueConstraint("request_id", name=op.f("uq_inbound_orders_request_id")),
    )

    op.create_table(
        "inventory_lots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("inbound_order_id", sa.Integer(), nullable=False),
        sa.Column("lot_number", sa.String(length=100), nullable=False),
        sa.Column("package_weight", sa.Numeric(14, 3), nullable=False),
        sa.Column(
            "status",
            enum_type("lot_status", "PENDING_SAMPLE", "ACTIVE", "CLOSED"),
            server_default="PENDING_SAMPLE",
            nullable=False,
        ),
        sa.Column("production_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("supplier_batch_number", sa.String(length=100), nullable=True),
        sa.Column("remark", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("package_weight > 0", name=op.f("ck_inventory_lots_package_weight_positive")),
        sa.CheckConstraint("length(trim(lot_number)) > 0", name=op.f("ck_inventory_lots_lot_number_not_blank")),
        sa.CheckConstraint(
            "expiry_date IS NULL OR production_date IS NULL OR expiry_date >= production_date",
            name=op.f("ck_inventory_lots_valid_date_range"),
        ),
        sa.ForeignKeyConstraint(
            ["material_id"], ["materials.id"], name=op.f("fk_inventory_lots_material_id_materials"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["inbound_order_id"], ["inbound_orders.id"], name=op.f("fk_inventory_lots_inbound_order_id_inbound_orders"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("material_id", "lot_number", name="uq_inventory_lots_material_lot"),
    )
    op.create_index(op.f("ix_inventory_lots_material_id"), "inventory_lots", ["material_id"])
    op.create_index(op.f("ix_inventory_lots_inbound_order_id"), "inventory_lots", ["inbound_order_id"])
    op.create_index("ix_inventory_lots_expiry_status", "inventory_lots", ["expiry_date", "status"])

    op.create_table(
        "inventory_packages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("lot_id", sa.Integer(), nullable=False),
        sa.Column("package_no", sa.Integer(), nullable=False),
        sa.Column("initial_weight", sa.Numeric(14, 3), nullable=False),
        sa.Column("current_weight", sa.Numeric(14, 3), nullable=False),
        sa.Column("opened", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "status",
            enum_type("package_status", "PENDING_SAMPLE", "AVAILABLE", "ISSUED", "EMPTY", "EXPIRED"),
            server_default="PENDING_SAMPLE",
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("package_no > 0", name=op.f("ck_inventory_packages_package_no_positive")),
        sa.CheckConstraint("initial_weight > 0", name=op.f("ck_inventory_packages_initial_weight_positive")),
        sa.CheckConstraint(
            "current_weight >= 0 AND current_weight <= initial_weight",
            name=op.f("ck_inventory_packages_current_weight_range"),
        ),
        sa.ForeignKeyConstraint(
            ["lot_id"], ["inventory_lots.id"], name=op.f("fk_inventory_packages_lot_id_inventory_lots"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("lot_id", "package_no", name="uq_inventory_packages_lot_number"),
    )
    op.create_index(op.f("ix_inventory_packages_lot_id"), "inventory_packages", ["lot_id"])

    op.create_table(
        "sample_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column("lot_id", sa.Integer(), nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=False),
        sa.Column("sample_weight", sa.Numeric(14, 3), server_default="0.060", nullable=False),
        sa.Column("sampled_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("operator_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(length=100), nullable=False),
        sa.Column("remark", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("sample_weight > 0", name=op.f("ck_sample_records_sample_weight_positive")),
        sa.CheckConstraint("length(trim(request_id)) > 0", name=op.f("ck_sample_records_request_id_not_blank")),
        sa.ForeignKeyConstraint(
            ["lot_id"], ["inventory_lots.id"], name=op.f("fk_sample_records_lot_id_inventory_lots"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["package_id"], ["inventory_packages.id"], name=op.f("fk_sample_records_package_id_inventory_packages"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"], ["users.id"], name=op.f("fk_sample_records_operator_id_users"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("request_id", name=op.f("uq_sample_records_request_id")),
        sa.UniqueConstraint("lot_id", name=op.f("uq_sample_records_lot_id")),
    )

    op.create_table(
        "issue_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_no", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column(
            "status",
            enum_type("issue_status", "PENDING", "ISSUED", "PARTIALLY_RETURNED", "RETURNED", "CLOSED", length=30),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("material_id", sa.Integer(), nullable=False),
        sa.Column("requested_weight", sa.Numeric(14, 3), nullable=False),
        sa.Column("actual_weight", sa.Numeric(14, 3), server_default="0.000", nullable=False),
        sa.Column("expected_return_weight", sa.Numeric(14, 3), server_default="0.000", nullable=False),
        sa.Column("returned_weight", sa.Numeric(14, 3), server_default="0.000", nullable=False),
        sa.Column("applicant_id", sa.Integer(), nullable=False),
        sa.Column("applicant_name", sa.String(length=100), nullable=False),
        sa.Column("issuer_id", sa.Integer(), nullable=True),
        sa.Column("issuer_name", sa.String(length=100), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remark", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("requested_weight > 0", name=op.f("ck_issue_orders_requested_weight_positive")),
        sa.CheckConstraint("actual_weight >= 0", name=op.f("ck_issue_orders_actual_weight_nonnegative")),
        sa.CheckConstraint("expected_return_weight >= 0", name=op.f("ck_issue_orders_expected_return_nonnegative")),
        sa.CheckConstraint("returned_weight >= 0", name=op.f("ck_issue_orders_returned_weight_nonnegative")),
        sa.CheckConstraint(
            "expected_return_weight <= actual_weight", name=op.f("ck_issue_orders_expected_return_within_actual")
        ),
        sa.CheckConstraint(
            "returned_weight <= expected_return_weight", name=op.f("ck_issue_orders_returned_within_expected")
        ),
        sa.CheckConstraint("length(trim(request_id)) > 0", name=op.f("ck_issue_orders_request_id_not_blank")),
        sa.ForeignKeyConstraint(
            ["material_id"], ["materials.id"], name=op.f("fk_issue_orders_material_id_materials"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["applicant_id"], ["users.id"], name=op.f("fk_issue_orders_applicant_id_users"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["issuer_id"], ["users.id"], name=op.f("fk_issue_orders_issuer_id_users"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("order_no", name=op.f("uq_issue_orders_order_no")),
        sa.UniqueConstraint("request_id", name=op.f("uq_issue_orders_request_id")),
    )

    op.create_index(op.f("ix_issue_orders_material_id"), "issue_orders", ["material_id"])

    op.create_table(
        "return_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_no", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column("issue_order_id", sa.Integer(), nullable=False),
        sa.Column("lot_id", sa.Integer(), nullable=False),
        sa.Column("return_weight", sa.Numeric(14, 3), nullable=False),
        sa.Column("returned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("operator_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(length=100), nullable=False),
        sa.Column("remark", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("return_weight > 0", name=op.f("ck_return_orders_return_weight_positive")),
        sa.CheckConstraint("length(trim(request_id)) > 0", name=op.f("ck_return_orders_request_id_not_blank")),
        sa.ForeignKeyConstraint(
            ["issue_order_id"], ["issue_orders.id"], name=op.f("fk_return_orders_issue_order_id_issue_orders"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["lot_id"], ["inventory_lots.id"], name=op.f("fk_return_orders_lot_id_inventory_lots"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"], ["users.id"], name=op.f("fk_return_orders_operator_id_users"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("order_no", name=op.f("uq_return_orders_order_no")),
        sa.UniqueConstraint("request_id", name=op.f("uq_return_orders_request_id")),
    )
    op.create_index(op.f("ix_return_orders_issue_order_id"), "return_orders", ["issue_order_id"])
    op.create_index(op.f("ix_return_orders_lot_id"), "return_orders", ["lot_id"])

    op.create_table(
        "inventory_transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transaction_no", sa.String(length=64), nullable=False),
        sa.Column("request_id", sa.String(length=100), nullable=False),
        sa.Column(
            "transaction_type",
            enum_type("transaction_type", "INBOUND", "SAMPLE", "ISSUE", "RETURN", "EXPIRED"),
            nullable=False,
        ),
        sa.Column("action_code", sa.String(length=32), nullable=False),
        sa.Column("lot_id", sa.Integer(), nullable=True),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("operator_id", sa.Integer(), nullable=False),
        sa.Column("operator_name", sa.String(length=100), nullable=False),
        sa.Column("inbound_order_id", sa.Integer(), nullable=True),
        sa.Column("sample_record_id", sa.Integer(), nullable=True),
        sa.Column("issue_order_id", sa.Integer(), nullable=True),
        sa.Column("return_order_id", sa.Integer(), nullable=True),
        sa.Column("remark", sa.String(length=500), nullable=True),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_inventory_transactions_quantity_positive")),
        sa.CheckConstraint("length(trim(action_code)) > 0", name=op.f("ck_inventory_transactions_action_code_not_blank")),
        sa.CheckConstraint("length(trim(request_id)) > 0", name=op.f("ck_inventory_transactions_request_id_not_blank")),
        sa.ForeignKeyConstraint(
            ["lot_id"], ["inventory_lots.id"], name=op.f("fk_inventory_transactions_lot_id_inventory_lots"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["operator_id"], ["users.id"], name=op.f("fk_inventory_transactions_operator_id_users"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["inbound_order_id"], ["inbound_orders.id"], name=op.f("fk_inventory_transactions_inbound_order_id_inbound_orders"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["sample_record_id"], ["sample_records.id"], name=op.f("fk_inventory_transactions_sample_record_id_sample_records"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["issue_order_id"], ["issue_orders.id"], name=op.f("fk_inventory_transactions_issue_order_id_issue_orders"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["return_order_id"], ["return_orders.id"], name=op.f("fk_inventory_transactions_return_order_id_return_orders"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("transaction_no", name=op.f("uq_inventory_transactions_transaction_no")),
        sa.UniqueConstraint("request_id", name=op.f("uq_inventory_transactions_request_id")),
    )
    op.create_index(op.f("ix_inventory_transactions_lot_id"), "inventory_transactions", ["lot_id"])
    op.create_index(op.f("ix_inventory_transactions_issue_order_id"), "inventory_transactions", ["issue_order_id"])
    op.create_index(
        "ix_inventory_transactions_lot_occurred", "inventory_transactions", ["lot_id", "occurred_at"]
    )
    op.create_index(
        "ix_inventory_transactions_type_occurred", "inventory_transactions", ["transaction_type", "occurred_at"]
    )

    op.create_table(
        "inventory_transaction_packages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transaction_id", sa.Integer(), nullable=False),
        sa.Column("package_id", sa.Integer(), nullable=True),
        sa.Column("lot_id", sa.Integer(), nullable=False),
        sa.Column("sequence_no", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Numeric(14, 3), nullable=False),
        sa.CheckConstraint("sequence_no > 0", name=op.f("ck_inventory_transaction_packages_sequence_no_positive")),
        sa.CheckConstraint("weight > 0", name=op.f("ck_inventory_transaction_packages_weight_positive")),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["inventory_transactions.id"], name=op.f("fk_inventory_transaction_packages_transaction_id_inventory_transactions"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["package_id"], ["inventory_packages.id"], name=op.f("fk_inventory_transaction_packages_package_id_inventory_packages"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["lot_id"], ["inventory_lots.id"], name=op.f("fk_inventory_transaction_packages_lot_id_inventory_lots"), ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "transaction_id", "sequence_no", name="uq_transaction_package_sequence"
        ),
        sa.UniqueConstraint(
            "transaction_id", "package_id", name="uq_transaction_package_package"
        ),
    )
    op.create_index(
        op.f("ix_inventory_transaction_packages_transaction_id"),
        "inventory_transaction_packages",
        ["transaction_id"],
    )
    op.create_index(
        op.f("ix_inventory_transaction_packages_lot_id"),
        "inventory_transaction_packages",
        ["lot_id"],
    )


def downgrade() -> None:
    op.drop_table("inventory_transaction_packages")
    op.drop_table("inventory_transactions")
    op.drop_table("return_orders")
    op.drop_table("issue_orders")
    op.drop_table("sample_records")
    op.drop_table("inventory_packages")
    op.drop_table("inventory_lots")
    op.drop_table("inbound_orders")
    op.drop_table("materials")
    op.drop_table("system_configs")
    op.drop_table("users")
