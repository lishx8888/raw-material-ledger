from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UTCDateTime
from app.models.enums import InboundStatus, IssueStatus, TransactionType
from app.models.inventory import InventoryLot, InventoryPackage, Material


QUANTITY = Numeric(14, 3)


class InboundOrder(TimestampMixin, Base):
    __tablename__ = "inbound_orders"
    __table_args__ = (
        CheckConstraint("length(trim(order_no)) > 0", name="order_no_not_blank"),
        CheckConstraint("length(trim(request_id)) > 0", name="request_id_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    request_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[InboundStatus] = mapped_column(
        Enum(
            InboundStatus,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="inbound_status",
        ),
        default=InboundStatus.PENDING_SAMPLE,
        server_default=InboundStatus.PENDING_SAMPLE.value,
        nullable=False,
    )
    received_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), nullable=False
    )
    operator_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False)
    operator_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT")
    )
    recorder_name: Mapped[str | None] = mapped_column(String(100))
    remark: Mapped[str | None] = mapped_column(String(500))

    lots: Mapped[list[InventoryLot]] = relationship(back_populates="inbound_order")


class SampleRecord(TimestampMixin, Base):
    __tablename__ = "sample_records"
    __table_args__ = (
        CheckConstraint("sample_weight > 0", name="sample_weight_positive"),
        CheckConstraint("length(trim(request_id)) > 0", name="request_id_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    lot_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_lots.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    package_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_packages.id", ondelete="RESTRICT"), nullable=False
    )
    sample_weight: Mapped[Decimal] = mapped_column(
        QUANTITY, default=Decimal("0.060"), server_default="0.060", nullable=False
    )
    sampled_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), nullable=False
    )
    operator_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False)
    operator_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT")
    )
    recorder_name: Mapped[str | None] = mapped_column(String(100))
    remark: Mapped[str | None] = mapped_column(String(500))
    pending_reentry: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    lot: Mapped[InventoryLot] = relationship(back_populates="sample_record")
    package: Mapped[InventoryPackage] = relationship()


class IssueOrder(TimestampMixin, Base):
    __tablename__ = "issue_orders"
    __table_args__ = (
        CheckConstraint("requested_weight > 0", name="requested_weight_positive"),
        CheckConstraint("actual_weight >= 0", name="actual_weight_nonnegative"),
        CheckConstraint("expected_return_weight >= 0", name="expected_return_nonnegative"),
        CheckConstraint("returned_weight >= 0", name="returned_weight_nonnegative"),
        CheckConstraint(
            "expected_return_weight <= actual_weight", name="expected_return_within_actual"
        ),
        CheckConstraint(
            "returned_weight <= expected_return_weight", name="returned_within_expected"
        ),
        CheckConstraint("length(trim(request_id)) > 0", name="request_id_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    request_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[IssueStatus] = mapped_column(
        Enum(
            IssueStatus,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=30,
            name="issue_status",
        ),
        default=IssueStatus.PENDING,
        server_default=IssueStatus.PENDING.value,
        nullable=False,
    )
    pending_reentry: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    requested_weight: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    actual_weight: Mapped[Decimal] = mapped_column(
        QUANTITY, default=Decimal("0.000"), server_default="0.000", nullable=False
    )
    expected_return_weight: Mapped[Decimal] = mapped_column(
        QUANTITY, default=Decimal("0.000"), server_default="0.000", nullable=False
    )
    returned_weight: Mapped[Decimal] = mapped_column(
        QUANTITY, default=Decimal("0.000"), server_default="0.000", nullable=False
    )
    applicant_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    applicant_name: Mapped[str] = mapped_column(String(100), nullable=False)
    applicant_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT")
    )
    issuer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    issuer_name: Mapped[str | None] = mapped_column(String(100))
    issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    remark: Mapped[str | None] = mapped_column(String(500))

    return_orders: Mapped[list[ReturnOrder]] = relationship(back_populates="issue_order")
    material: Mapped[Material] = relationship()
    inventory_transactions: Mapped[list[InventoryTransaction]] = relationship(
        back_populates="issue_order"
    )


class ReturnOrder(TimestampMixin, Base):
    __tablename__ = "return_orders"
    __table_args__ = (
        CheckConstraint("return_weight > 0", name="return_weight_positive"),
        CheckConstraint("length(trim(request_id)) > 0", name="request_id_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    request_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    issue_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("issue_orders.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    pending_reentry: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    issue_snapshot: Mapped[str | None] = mapped_column(Text)
    lot_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_lots.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    return_weight: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    weight_overridden: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    returned_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), nullable=False
    )
    operator_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False)
    operator_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT")
    )
    recorder_name: Mapped[str | None] = mapped_column(String(100))
    remark: Mapped[str | None] = mapped_column(String(500))

    issue_order: Mapped[IssueOrder | None] = relationship(back_populates="return_orders")
    material: Mapped[Material] = relationship()
    lot: Mapped[InventoryLot] = relationship()
    inventory_transactions: Mapped[list[InventoryTransaction]] = relationship(
        back_populates="return_order"
    )


class ReplayRun(Base):
    __tablename__ = "replay_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    request_id: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), nullable=False
    )


class BusinessEditLog(Base):
    """单据更正审计：记录每次编辑的原因、变更前后取值与对应重放批次。"""

    __tablename__ = "business_edit_logs"
    __table_args__ = (
        CheckConstraint("length(trim(request_id)) > 0", name="edit_request_id_not_blank"),
        CheckConstraint("length(trim(reason)) > 0", name="edit_reason_not_blank"),
        CheckConstraint("length(trim(entity_type)) > 0", name="edit_entity_type_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    operator_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    before_data: Mapped[str | None] = mapped_column(Text)
    after_data: Mapped[str | None] = mapped_column(Text)
    replay_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("replay_runs.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), nullable=False
    )


class InventoryTransaction(Base):
    __tablename__ = "inventory_transactions"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("version_no > 0", name="version_no_positive"),
        CheckConstraint("length(trim(action_code)) > 0", name="action_code_not_blank"),
        CheckConstraint("length(trim(request_id)) > 0", name="request_id_not_blank"),
        UniqueConstraint("root_transaction_id", "version_no", name="uq_transaction_version"),
        Index(
            "uq_inventory_transactions_current_no",
            "transaction_no",
            unique=True,
            sqlite_where=text("is_current = 1"),
            postgresql_where=text("is_current"),
        ),
        Index(
            "uq_inventory_transactions_current_request",
            "request_id",
            unique=True,
            sqlite_where=text("is_current = 1"),
            postgresql_where=text("is_current"),
        ),
        Index("ix_inventory_transactions_lot_occurred", "lot_id", "occurred_at"),
        Index("ix_inventory_transactions_type_occurred", "transaction_type", "occurred_at"),
        Index("ix_inventory_transactions_current_material", "material_id", "is_current"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_no: Mapped[str] = mapped_column(String(64), nullable=False)
    request_id: Mapped[str] = mapped_column(String(100), nullable=False)
    request_fingerprint: Mapped[str | None] = mapped_column(String(64))
    root_transaction_id: Mapped[int | None] = mapped_column(Integer, index=True)
    version_no: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False, index=True
    )
    replay_run_id: Mapped[int | None] = mapped_column(
        ForeignKey("replay_runs.id", ondelete="RESTRICT"), index=True
    )
    event_data: Mapped[str | None] = mapped_column(Text)
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    transaction_type: Mapped[TransactionType] = mapped_column(
        Enum(
            TransactionType,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="transaction_type",
        ),
        nullable=False,
    )
    # 只保存稳定动作编码，显示名称后续通过 system_configs 配置。
    action_code: Mapped[str] = mapped_column(String(32), nullable=False)
    # 跨批次流水由明细记录批次，主表批次仅用于单批次快捷查询。
    lot_id: Mapped[int | None] = mapped_column(
        ForeignKey("inventory_lots.id", ondelete="RESTRICT"), index=True
    )
    quantity: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), nullable=False
    )
    operator_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    operator_name: Mapped[str] = mapped_column(String(100), nullable=False)
    operator_employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="RESTRICT")
    )
    recorder_name: Mapped[str | None] = mapped_column(String(100))
    inbound_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("inbound_orders.id", ondelete="RESTRICT")
    )
    sample_record_id: Mapped[int | None] = mapped_column(
        ForeignKey("sample_records.id", ondelete="RESTRICT")
    )
    issue_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("issue_orders.id", ondelete="RESTRICT"), index=True
    )
    return_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("return_orders.id", ondelete="RESTRICT")
    )
    remark: Mapped[str | None] = mapped_column(String(500))

    lot: Mapped[InventoryLot | None] = relationship()
    material: Mapped[Material] = relationship()
    inbound_order: Mapped[InboundOrder | None] = relationship(
        foreign_keys=[inbound_order_id]
    )
    sample_record: Mapped[SampleRecord | None] = relationship(
        foreign_keys=[sample_record_id]
    )
    issue_order: Mapped[IssueOrder | None] = relationship(
        back_populates="inventory_transactions",
        foreign_keys=[issue_order_id],
    )
    return_order: Mapped[ReturnOrder | None] = relationship(
        back_populates="inventory_transactions",
        foreign_keys=[return_order_id],
    )
    package_details: Mapped[list[InventoryTransactionPackage]] = relationship(
        back_populates="transaction",
        order_by="InventoryTransactionPackage.sequence_no",
        cascade="save-update, merge",
        passive_deletes=True,
    )


class InventoryTransactionPackage(Base):
    __tablename__ = "inventory_transaction_packages"
    __table_args__ = (
        UniqueConstraint(
            "transaction_id", "sequence_no", name="uq_transaction_package_sequence"
        ),
        UniqueConstraint(
            "transaction_id", "package_id", name="uq_transaction_package_package"
        ),
        CheckConstraint("sequence_no > 0", name="sequence_no_positive"),
        CheckConstraint("weight > 0", name="weight_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_transactions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    # 退料只需领用单和批次，故明细不强制关联原包装。
    package_id: Mapped[int | None] = mapped_column(
        ForeignKey("inventory_packages.id", ondelete="RESTRICT")
    )
    lot_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_lots.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    sequence_no: Mapped[int] = mapped_column(Integer, nullable=False)
    weight: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)

    transaction: Mapped[InventoryTransaction] = relationship(back_populates="package_details")
    package: Mapped[InventoryPackage | None] = relationship()
    lot: Mapped[InventoryLot] = relationship()
