import csv
import io
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import get_settings
from app.models.enums import TransactionType
from app.models.inventory import InventoryLot, Material
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReturnOrder,
    SampleRecord,
)
from app.schemas.ledger import LedgerEntryResponse, LedgerPackageDetailResponse
from app.schemas.material import MaterialResponse
from app.services.configs import get_config_value
from app.services.issue_selection import quantize


MAX_EXPORT_ROWS = 10000
ACTION_NAMES = {
    TransactionType.INBOUND: "原料入库",
    TransactionType.SAMPLE: "取样",
    TransactionType.ISSUE: "乳化领用",
    TransactionType.RETURN: "退料",
    TransactionType.EXPIRED: "过期",
}


@dataclass(frozen=True)
class LedgerFilters:
    date_from: date | None = None
    date_to: date | None = None
    material_id: int | None = None
    lot_number: str | None = None
    action_type: TransactionType | None = None
    operator_id: int | None = None
    operator_name: str | None = None
    order_no: str | None = None


def ledger_load_options():
    details = selectinload(InventoryTransaction.package_details)
    return (
        joinedload(InventoryTransaction.material),
        details.joinedload(InventoryTransactionPackage.lot),
        details.joinedload(InventoryTransactionPackage.package),
        joinedload(InventoryTransaction.inbound_order),
        joinedload(InventoryTransaction.issue_order),
        joinedload(InventoryTransaction.return_order),
        joinedload(InventoryTransaction.sample_record)
        .joinedload(SampleRecord.lot)
        .joinedload(InventoryLot.inbound_order),
    )


def _ledger_order_by():
    """台账按原料名称归集：同名原料（可对应多个原料编码）连续排列，组内按发生时间升序。"""
    return (
        func.lower(Material.name),
        Material.name,
        InventoryTransaction.occurred_at,
        InventoryTransaction.id,
    )


def _ledger_statement(filters: LedgerFilters):
    statement = (
        select(InventoryTransaction)
        .join(Material, InventoryTransaction.material_id == Material.id)
        .where(InventoryTransaction.is_current.is_(True))
        .options(*ledger_load_options())
    )
    timezone = get_settings().timezone
    if filters.date_from is not None:
        start = datetime.combine(filters.date_from, time.min, tzinfo=timezone)
        statement = statement.where(InventoryTransaction.occurred_at >= start)
    if filters.date_to is not None:
        end = datetime.combine(
            filters.date_to + timedelta(days=1), time.min, tzinfo=timezone
        )
        statement = statement.where(InventoryTransaction.occurred_at < end)
    if filters.material_id is not None:
        target_name = (
            select(Material.name)
            .where(Material.id == filters.material_id)
            .scalar_subquery()
        )
        statement = statement.where(
            func.lower(Material.name) == func.lower(target_name)
        )
    if filters.lot_number and filters.lot_number.strip():
        statement = statement.where(
            InventoryTransaction.package_details.any(
                InventoryTransactionPackage.lot.has(
                    InventoryLot.lot_number.contains(filters.lot_number.strip())
                )
            )
        )
    if filters.action_type is not None:
        statement = statement.where(
            InventoryTransaction.transaction_type == filters.action_type
        )
    if filters.operator_id is not None:
        statement = statement.where(
            InventoryTransaction.operator_id == filters.operator_id
        )
    if filters.operator_name and filters.operator_name.strip():
        statement = statement.where(
            InventoryTransaction.operator_name.contains(filters.operator_name.strip())
        )
    if filters.order_no and filters.order_no.strip():
        order_no = filters.order_no.strip()
        statement = statement.where(
            or_(
                InventoryTransaction.inbound_order.has(
                    InboundOrder.order_no.contains(order_no)
                ),
                InventoryTransaction.issue_order.has(IssueOrder.order_no.contains(order_no)),
                InventoryTransaction.return_order.has(
                    ReturnOrder.order_no.contains(order_no)
                ),
                InventoryTransaction.sample_record.has(
                    SampleRecord.lot.has(
                        InventoryLot.inbound_order.has(
                            InboundOrder.order_no.contains(order_no)
                        )
                    )
                ),
            )
        )
    return statement


def _related_order_no(transaction: InventoryTransaction) -> str | None:
    if transaction.inbound_order is not None:
        return transaction.inbound_order.order_no
    if transaction.issue_order is not None:
        return transaction.issue_order.order_no
    if transaction.return_order is not None:
        return transaction.return_order.order_no
    if (
        transaction.sample_record is not None
        and transaction.sample_record.lot.inbound_order is not None
    ):
        return transaction.sample_record.lot.inbound_order.order_no
    return None


def serialize_ledger(
    transactions: list[InventoryTransaction], issue_action_name: str
) -> list[LedgerEntryResponse]:
    return [
        LedgerEntryResponse(
            id=transaction.id,
            transaction_no=transaction.transaction_no,
            request_id=transaction.request_id,
            root_transaction_id=transaction.root_transaction_id,
            version_no=transaction.version_no,
            is_current=transaction.is_current,
            replay_run_id=transaction.replay_run_id,
            transaction_type=transaction.transaction_type,
            action_code=transaction.action_code,
            action_name=(
                issue_action_name
                if transaction.transaction_type == TransactionType.ISSUE
                else ACTION_NAMES[transaction.transaction_type]
            ),
            material=MaterialResponse.model_validate(transaction.material),
            quantity=transaction.quantity,
            requested_weight=(
                transaction.issue_order.requested_weight
                if transaction.transaction_type == TransactionType.ISSUE
                else None
            ),
            expected_return_weight=(
                quantize(transaction.quantity - transaction.issue_order.requested_weight)
                if transaction.transaction_type == TransactionType.ISSUE
                else None
            ),
            occurred_at=transaction.occurred_at,
            operator_id=transaction.operator_id,
            operator_name=transaction.operator_name,
            related_order_no=_related_order_no(transaction),
            remark=transaction.remark,
            packages=[
                LedgerPackageDetailResponse(
                    sequence_no=detail.sequence_no,
                    lot_id=detail.lot_id,
                    lot_number=detail.lot.lot_number,
                    package_id=detail.package_id,
                    package_no=detail.package.package_no if detail.package else None,
                    initial_weight=detail.package.initial_weight if detail.package else None,
                    weight=detail.weight,
                )
                for detail in sorted(
                    transaction.package_details, key=lambda detail: detail.sequence_no
                )
            ],
        )
        for transaction in transactions
    ]


def list_ledger(
    db: Session, filters: LedgerFilters, offset: int = 0, limit: int = 200
) -> list[LedgerEntryResponse]:
    transactions = list(
        db.scalars(
            _ledger_statement(filters)
            .order_by(*_ledger_order_by())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return serialize_ledger(transactions, get_config_value(db, "issue_action_name"))


def list_transaction_versions(
    db: Session, request_id: str
) -> list[LedgerEntryResponse]:
    transactions = list(
        db.scalars(
            select(InventoryTransaction)
            .where(InventoryTransaction.request_id == request_id)
            .options(*ledger_load_options())
            .order_by(InventoryTransaction.root_transaction_id, InventoryTransaction.version_no)
        ).all()
    )
    if not transactions:
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="库存流水不存在")
    return serialize_ledger(transactions, get_config_value(db, "issue_action_name"))


def export_ledger(
    db: Session, filters: LedgerFilters
) -> tuple[list[LedgerEntryResponse], bool]:
    transactions = list(
        db.scalars(
            _ledger_statement(filters)
            .order_by(*_ledger_order_by())
            .limit(MAX_EXPORT_ROWS + 1)
        ).all()
    )
    truncated = len(transactions) > MAX_EXPORT_ROWS
    return (
        serialize_ledger(
            transactions[:MAX_EXPORT_ROWS], get_config_value(db, "issue_action_name")
        ),
        truncated,
    )


def _csv_safe(value: str) -> str:
    return f"'{value}" if value.startswith(("=", "+", "-", "@")) else value


def ledger_csv(entries: list[LedgerEntryResponse]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "流水号",
            "动作编码",
            "动作显示名",
            "原料编码",
            "原料名称",
            "数量(kg)",
            "批次明细",
            "包装明细",
            "操作人",
            "发生时间",
            "关联单号",
            "备注",
        ]
    )
    for entry in entries:
        lots = "；".join(
            f"{item.lot_number}:{format(item.weight, '.3f')}kg"
            for item in entry.packages
        )
        packages = "；".join(
            f"{item.lot_number}/"
            f"{item.package_no if item.package_no is not None else '无原包装'}:"
            f"{format(item.weight, '.3f')}kg"
            for item in entry.packages
        )
        writer.writerow(
            [
                entry.transaction_no,
                entry.action_code,
                _csv_safe(entry.action_name),
                entry.material.code,
                _csv_safe(entry.material.name),
                format(entry.quantity, ".3f"),
                _csv_safe(lots),
                _csv_safe(packages),
                _csv_safe(entry.operator_name),
                entry.occurred_at.isoformat(),
                _csv_safe(entry.related_order_no or ""),
                _csv_safe(entry.remark or ""),
            ]
        )
    return output.getvalue().encode("utf-8-sig")
