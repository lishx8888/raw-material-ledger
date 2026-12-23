import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import get_settings
from app.models.enums import (
    MaterialCategory,
    MaterialScope,
    PackagingKind,
    TransactionType,
)
from app.models.inventory import InventoryLot, Material
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReturnOrder,
    SampleRecord,
)
from app.schemas.ledger import (
    LatestLedgerMaterialResponse,
    LedgerEntryResponse,
    LedgerLotLineResponse,
    LedgerPackageDetailResponse,
)
from app.schemas.material import MaterialResponse
from app.services.configs import get_config_value
from app.services.issue_selection import ZERO, quantize


MAX_EXPORT_ROWS = 10000
ACTION_NAMES = {
    TransactionType.INBOUND: "入库",
    TransactionType.SAMPLE: "取样",
    TransactionType.ISSUE: "领料",
    TransactionType.RETURN: "退料",
    TransactionType.EXPIRED: "过期",
}
ACTION_NAME_CONFIG_KEYS = {
    TransactionType.INBOUND: "inbound_action_name",
    TransactionType.SAMPLE: "sample_action_name",
    TransactionType.ISSUE: "issue_action_name",
    TransactionType.RETURN: "return_action_name",
    TransactionType.EXPIRED: "expired_action_name",
}


def action_display_names(db: Session) -> dict[TransactionType, str]:
    return {
        transaction_type: get_config_value(db, key)
        for transaction_type, key in ACTION_NAME_CONFIG_KEYS.items()
    }
TRANSACTION_TYPE_RANK = {
    TransactionType.INBOUND: 0,
    TransactionType.SAMPLE: 1,
    TransactionType.ISSUE: 2,
    TransactionType.RETURN: 3,
    TransactionType.EXPIRED: 4,
}


@dataclass(frozen=True)
class LedgerFilters:
    date_from: date | None = None
    date_to: date | None = None
    material_id: int | None = None
    material_scope: MaterialScope | None = None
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


def _transaction_type_rank():
    return case(
        (InventoryTransaction.transaction_type == TransactionType.INBOUND, 0),
        (InventoryTransaction.transaction_type == TransactionType.SAMPLE, 1),
        (InventoryTransaction.transaction_type == TransactionType.ISSUE, 2),
        (InventoryTransaction.transaction_type == TransactionType.RETURN, 3),
        (InventoryTransaction.transaction_type == TransactionType.EXPIRED, 4),
        else_=9,
    )


def _ledger_order_by():
    """台账按原料名称归集；组内按时间升序，同秒按业务顺序（入库→取样→领用→退料→过期）与 ID 排序。"""
    return (
        func.lower(Material.name),
        Material.name,
        InventoryTransaction.occurred_at,
        _transaction_type_rank(),
        InventoryTransaction.id,
    )


def _apply_material_scope(statement, scope: MaterialScope | None):
    if scope is None:
        return statement
    if scope == MaterialScope.RAW:
        return statement.where(Material.material_category == MaterialCategory.RAW)
    if scope == MaterialScope.INNER:
        return statement.where(
            Material.material_category == MaterialCategory.PACKAGING,
            Material.packaging_kind == PackagingKind.INNER,
        )
    return statement.where(
        Material.material_category == MaterialCategory.PACKAGING,
        or_(
            Material.packaging_kind == PackagingKind.OUTER,
            Material.packaging_kind.is_(None),
        ),
    )


def _ledger_statement(filters: LedgerFilters):
    statement = (
        select(InventoryTransaction)
        .join(Material, InventoryTransaction.material_id == Material.id)
        .where(InventoryTransaction.is_current.is_(True))
        .options(*ledger_load_options())
    )
    statement = _apply_material_scope(statement, filters.material_scope)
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


def material_unit_label(material) -> str:
    if material.material_category == MaterialCategory.PACKAGING:
        return "pc"
    return material.unit or "kg"


def signed_ledger_quantity(
    transaction_type: TransactionType, quantity
) -> "Decimal":
    if transaction_type in (TransactionType.INBOUND, TransactionType.RETURN):
        return quantity
    return -quantity


def _ledger_running_balances(
    db: Session, material_id: int | None = None
) -> tuple[dict[int, "Decimal"], dict[int, dict[int, "Decimal"]]]:
    """计算全量历史逐笔结存（不受展示筛选影响）。

    返回：(每笔流水的原料整体结存, 每笔流水中各批次 lot_id 在该笔流水后的独立结存)。
    """
    statement = (
        select(InventoryTransaction)
        .join(Material, InventoryTransaction.material_id == Material.id)
        .where(InventoryTransaction.is_current.is_(True))
        .options(
            joinedload(InventoryTransaction.material),
            selectinload(InventoryTransaction.package_details).joinedload(
                InventoryTransactionPackage.lot
            ),
        )
    )
    if material_id is not None:
        target_name = (
            select(Material.name)
            .where(Material.id == material_id)
            .scalar_subquery()
        )
        statement = statement.where(
            func.lower(Material.name) == func.lower(target_name)
        )
    transactions = db.scalars(
        statement.order_by(
            InventoryTransaction.occurred_at,
            _transaction_type_rank(),
            InventoryTransaction.id,
        )
    ).all()
    overall_by_material: dict[str, "Decimal"] = {}
    lot_balances: dict[int, "Decimal"] = {}
    overall_after: dict[int, "Decimal"] = {}
    lot_after: dict[int, dict[int, "Decimal"]] = {}
    for transaction in transactions:
        signed_quantity = signed_ledger_quantity(
            transaction.transaction_type, transaction.quantity
        )
        material_key = transaction.material.name.lower()
        material_total = quantize(
            overall_by_material.get(material_key, ZERO) + signed_quantity
        )
        overall_by_material[material_key] = material_total
        overall_after[transaction.id] = material_total
        sign = 1 if signed_quantity >= 0 else -1
        deltas: dict[int, "Decimal"] = {}
        for detail in transaction.package_details:
            deltas[detail.lot_id] = quantize(
                deltas.get(detail.lot_id, ZERO) + detail.weight
            )
        after_for_transaction: dict[int, "Decimal"] = {}
        for lot_id, weight in deltas.items():
            balance = quantize(lot_balances.get(lot_id, ZERO) + sign * weight)
            lot_balances[lot_id] = balance
            after_for_transaction[lot_id] = balance
        lot_after[transaction.id] = after_for_transaction
    return overall_after, lot_after


def latest_ledger_material(
    db: Session, material_scope: MaterialScope | None = None
) -> LatestLedgerMaterialResponse | None:
    statement = (
        select(
            Material.id,
            Material.name,
            Material.code,
            InventoryTransaction.occurred_at,
        )
        .join(Material, InventoryTransaction.material_id == Material.id)
        .where(InventoryTransaction.is_current.is_(True))
    )
    statement = _apply_material_scope(statement, material_scope)
    row = db.execute(
        statement.order_by(
            InventoryTransaction.occurred_at.desc(),
            InventoryTransaction.id.desc(),
        ).limit(1)
    ).first()
    if row is None:
        return None
    return LatestLedgerMaterialResponse(
        material_id=row.id,
        material_name=row.name,
        material_code=row.code,
        occurred_at=row.occurred_at,
    )


def _lot_lines(
    transaction: InventoryTransaction,
    lot_balances: dict[int, "Decimal"] | None = None,
    lot_number: str | None = None,
) -> list[LedgerLotLineResponse]:
    details = sorted(
        transaction.package_details, key=lambda detail: detail.sequence_no
    )
    grouped: list[tuple[int, str, "Decimal"]] = []
    for detail in details:
        for index, (existing_lot_id, existing_lot_number, weight) in enumerate(grouped):
            if existing_lot_id == detail.lot_id:
                grouped[index] = (
                    existing_lot_id,
                    existing_lot_number,
                    quantize(weight + detail.weight),
                )
                break
        else:
            grouped.append(
                (detail.lot_id, detail.lot.lot_number, quantize(detail.weight))
            )
    lines = [
        LedgerLotLineResponse(
            lot_id=lot_id,
            lot_number=group_lot_number,
            weight=weight,
            balance_weight=(
                lot_balances.get(lot_id) if lot_balances is not None else None
            ),
        )
        for lot_id, group_lot_number, weight in grouped
    ]
    if lot_number and lot_number.strip():
        needle = lot_number.strip().lower()
        lines = [
            line for line in lines if needle in line.lot_number.lower()
        ]
    return lines


def serialize_ledger(
    transactions: list[InventoryTransaction],
    action_names: dict[TransactionType, str],
    balances: dict[int, "Decimal"] | None = None,
    lot_balances: dict[int, dict[int, "Decimal"]] | None = None,
    lot_number: str | None = None,
) -> list[LedgerEntryResponse]:
    entries = [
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
            action_name=action_names.get(
                transaction.transaction_type,
                ACTION_NAMES[transaction.transaction_type],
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
            operator_employee_id=transaction.operator_employee_id,
            recorder_name=transaction.recorder_name,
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
            balance_weight=(
                balances.get(transaction.id) if balances is not None else None
            ),
            lot_lines=_lot_lines(
                transaction,
                lot_balances.get(transaction.id) if lot_balances is not None else None,
                lot_number,
            ),
        )
        for transaction in transactions
    ]
    if lot_number and lot_number.strip():
        entries = [entry for entry in entries if entry.lot_lines]
    return entries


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
    balances, lot_balances = _ledger_running_balances(db, filters.material_id)
    return serialize_ledger(
        transactions,
        action_display_names(db),
        balances,
        lot_balances,
        filters.lot_number,
    )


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
    return serialize_ledger(transactions, action_display_names(db))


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
    balances, lot_balances = _ledger_running_balances(db, filters.material_id)
    return (
        serialize_ledger(
            transactions[:MAX_EXPORT_ROWS],
            action_display_names(db),
            balances,
            lot_balances,
            filters.lot_number,
        ),
        truncated,
    )


def _csv_safe(value: str) -> str:
    return f"'{value}" if value.startswith(("=", "+", "-", "@")) else value


def _ledger_date(value: datetime) -> str:
    app_timezone = get_settings().timezone
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(app_timezone).strftime("%Y/%m/%d")


def ledger_remark(entry: LedgerEntryResponse) -> str:
    return entry.action_name


def _ledger_lot_numbers(entry: LedgerEntryResponse) -> str:
    seen: list[str] = []
    for package in entry.packages:
        if package.lot_number not in seen:
            seen.append(package.lot_number)
    return "、".join(seen)


@dataclass(frozen=True)
class _LedgerCsvLine:
    material_key: str
    material_code: str
    material_name: str
    material_unit: str
    group_key: str
    occurred_at: datetime
    type_rank: int
    entry_id: int
    lot_number: str
    weight: str
    balance: str
    inbound: bool
    date_text: str
    operator_name: str
    remark: str


def format_csv_quantity(value, unit: str) -> str:
    """CSV 数量格式：包材（pc）输出整数不带三位小数，原料保留三位小数。"""
    if unit != "pc":
        return format(value, ".3f")
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _ledger_csv_rows(entries: list[LedgerEntryResponse]) -> list[_LedgerCsvLine]:
    """按批次分组完整排列：批次按首次发生时间升序，批内按时间与业务类型顺序升序。"""
    raw: list[_LedgerCsvLine] = []
    for entry in entries:
        inbound = entry.transaction_type in (
            TransactionType.INBOUND,
            TransactionType.RETURN,
        )
        date_text = _ledger_date(entry.occurred_at)
        type_rank = TRANSACTION_TYPE_RANK.get(entry.transaction_type, 9)
        material_key = entry.material.name.strip().lower()
        unit = material_unit_label(entry.material)
        if entry.lot_lines:
            for line in entry.lot_lines:
                raw.append(
                    _LedgerCsvLine(
                        material_key=material_key,
                        material_code=entry.material.code,
                        material_name=entry.material.name,
                        material_unit=unit,
                        group_key=f"lot:{line.lot_id}",
                        occurred_at=entry.occurred_at,
                        type_rank=type_rank,
                        entry_id=entry.id,
                        lot_number=line.lot_number,
                        weight=format_csv_quantity(line.weight, unit),
                        balance=(
                            format_csv_quantity(line.balance_weight, unit)
                            if line.balance_weight is not None
                            else ""
                        ),
                        inbound=inbound,
                        date_text=date_text,
                        operator_name=entry.operator_name,
                        remark=ledger_remark(entry),
                    )
                )
        else:
            raw.append(
                _LedgerCsvLine(
                    material_key=material_key,
                    material_code=entry.material.code,
                    material_name=entry.material.name,
                    material_unit=unit,
                    group_key=f"entry:{entry.id}",
                    occurred_at=entry.occurred_at,
                    type_rank=type_rank,
                    entry_id=entry.id,
                    lot_number=_ledger_lot_numbers(entry),
                    weight=format_csv_quantity(entry.quantity, unit),
                    balance=(
                        format_csv_quantity(entry.balance_weight, unit)
                        if entry.balance_weight is not None
                        else ""
                    ),
                    inbound=inbound,
                    date_text=date_text,
                    operator_name=entry.operator_name,
                    remark=ledger_remark(entry),
                )
            )
    first_by_group: dict[tuple[str, str], tuple[datetime, int, int]] = {}
    for row in raw:
        key = (row.material_key, row.group_key)
        candidate = (row.occurred_at, row.type_rank, row.entry_id)
        existing = first_by_group.get(key)
        if existing is None or candidate < existing:
            first_by_group[key] = candidate
    raw.sort(
        key=lambda row: (
            row.material_key,
            first_by_group[(row.material_key, row.group_key)],
            row.group_key,
            row.occurred_at,
            row.type_rank,
            row.entry_id,
        )
    )
    return raw


def ledger_csv_row_count(entries: list[LedgerEntryResponse]) -> int:
    return len(_ledger_csv_rows(entries))


_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def _safe_filename_part(value: str | None, fallback: str) -> str:
    cleaned = _INVALID_FILENAME_CHARS.sub("_", (value or "").strip()).strip(" ._")
    return cleaned[:40] or fallback


def ledger_export_filename(db: Session, filters: LedgerFilters) -> str:
    date_text = datetime.now(get_settings().timezone).strftime("%Y%m%d")
    if filters.material_id is not None:
        material = db.get(Material, filters.material_id)
        if material is not None:
            if material.material_category == MaterialCategory.PACKAGING:
                scope_name = (
                    "内包材"
                    if material.packaging_kind == PackagingKind.INNER
                    else "外包材"
                )
            else:
                scope_name = "原料"
            name = _safe_filename_part(material.name, "物料")
            code = _safe_filename_part(material.code, str(material.id))
            return f"库存台账_{scope_name}_{name}_{code}_{date_text}.csv"
    scope_names = {
        MaterialScope.RAW: "原料",
        MaterialScope.INNER: "内包材",
        MaterialScope.OUTER: "外包材",
    }
    scope_name = scope_names.get(filters.material_scope, "全部")
    if filters.material_scope is None:
        return f"库存台账_全部_{date_text}.csv"
    return f"库存台账_{scope_name}_全部_{date_text}.csv"


def ledger_csv(
    entries: list[LedgerEntryResponse], include_material: bool = False
) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    lines = _ledger_csv_rows(entries)
    units = {line.material_unit for line in lines}
    single_unit = next(iter(units)) if len(units) == 1 else ""
    header = [
        "入库时间",
        f"入库数量 {single_unit}".strip(),
        "出库时间",
        f"出库数量 {single_unit}".strip(),
        f"库存剩余 {single_unit}".strip(),
        "操作者",
        "备注",
        "批号",
        "原料名称",
    ]
    if include_material:
        header = [*header, "原料编码"]
    writer.writerow(header)

    def with_unit(value: str, unit: str) -> str:
        if not value or single_unit:
            return value
        return f"{value} {unit}"

    for line in lines:
        row = [
            line.date_text if line.inbound else "",
            with_unit(line.weight, line.material_unit) if line.inbound else "",
            "" if line.inbound else line.date_text,
            "" if line.inbound else with_unit(line.weight, line.material_unit),
            with_unit(line.balance, line.material_unit),
            _csv_safe(line.operator_name),
            _csv_safe(line.remark),
            _csv_safe(line.lot_number),
            _csv_safe(line.material_name),
        ]
        if include_material:
            row = [
                *row,
                _csv_safe(line.material_code),
            ]
        writer.writerow(row)
    return output.getvalue().encode("utf-8-sig")
