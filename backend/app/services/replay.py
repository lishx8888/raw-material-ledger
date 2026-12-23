from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import (
    InboundStatus,
    IssueStatus,
    LotStatus,
    MaterialCategory,
    PackageStatus,
    TransactionType,
)
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReplayRun,
    ReturnOrder,
    SampleRecord,
)
from app.models.user import User
from app.services.issue_selection import (
    IssuePlan,
    IssueSelectionItem,
    ZERO,
    quantize,
)
from app.services.material_groups import group_materials_for


EVENT_PRIORITY = {
    "INBOUND": 0,
    "SAMPLE": 1,
    "ISSUE": 2,
    "RETURN": 3,
    "EXPIRED": 4,
}


@dataclass
class PackageState:
    package: InventoryPackage
    lot: InventoryLot
    current_weight: Decimal = ZERO
    opened: bool = False
    status: PackageStatus = PackageStatus.PENDING_SAMPLE

    @property
    def lot_id(self) -> int:
        return self.package.lot_id

    @property
    def id(self) -> int:
        return self.package.id


@dataclass
class LotState:
    lot: InventoryLot
    status: LotStatus = LotStatus.PENDING_SAMPLE
    received_at: datetime | None = None


@dataclass
class SelectionItem:
    package: PackageState
    weight: Decimal


@dataclass
class IssueResult:
    order: IssueOrder
    actual_weight: Decimal
    expected_return_weight: Decimal
    items: list[SelectionItem]
    returned_weight: Decimal = ZERO
    status: IssueStatus = IssueStatus.PENDING
    closed_at: datetime | None = None
    pending_reentry: bool = False


@dataclass(frozen=True)
class DetailSpec:
    package_id: int
    lot_id: int
    sequence_no: int
    weight: Decimal


@dataclass
class TransactionSpec:
    key: tuple
    transaction_no: str
    request_id: str
    request_fingerprint: str | None
    material_id: int
    transaction_type: TransactionType
    lot_id: int | None
    quantity: Decimal
    occurred_at: datetime
    operator_id: int
    operator_name: str
    operator_employee_id: int | None
    recorder_name: str | None
    remark: str | None
    details: list[DetailSpec]
    inbound_order_id: int | None = None
    sample_record_id: int | None = None
    issue_order_id: int | None = None
    return_order_id: int | None = None
    event_data: str | None = None


@dataclass
class Event:
    kind: str
    occurred_at: datetime
    stable_id: int
    request_id: str
    source: Any
    root: InventoryTransaction | None = None


@dataclass
class PendingExpiry:
    lot_id: int
    request_id: str
    fingerprint: str
    expired_at: datetime
    operator: User
    remark: str | None
    operator_name: str | None = None
    operator_employee_id: int | None = None


@dataclass
class ReplayResult:
    material: Material
    materials: list[Material] = field(default_factory=list)
    packages: dict[int, PackageState] = field(default_factory=dict)
    lots: dict[int, LotState] = field(default_factory=dict)
    inbound_statuses: dict[int, InboundStatus] = field(default_factory=dict)
    issues: dict[int, IssueResult] = field(default_factory=dict)
    transactions: dict[tuple, TransactionSpec] = field(default_factory=dict)
    sample_times: dict[int, datetime] = field(default_factory=dict)
    sample_adjustments: list[dict] = field(default_factory=list)
    pending_samples: set[int] = field(default_factory=set)
    pending_returns: set[int] = field(default_factory=set)
    last_returned_package: tuple[int, int] | None = None


def lock_material(db: Session, material_id: int) -> Material:
    material = db.scalar(
        select(Material).where(Material.id == material_id).with_for_update()
    )
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="原料不存在")
    group_ids = [item.id for item in group_materials_for(db, material)]
    if len(group_ids) > 1:
        list(
            db.scalars(
                select(Material)
                .where(Material.id.in_(group_ids))
                .order_by(Material.id)
                .with_for_update()
            ).all()
        )
    return material


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _local_date(value: datetime):
    from app.config import get_settings

    return _utc(value).astimezone(get_settings().timezone).date()


def _event_sort_key(event: Event) -> tuple:
    return (
        _utc(event.occurred_at),
        EVENT_PRIORITY[event.kind],
        event.request_id,
        event.stable_id,
    )


def _transaction_key(transaction: InventoryTransaction) -> tuple:
    kind = transaction.transaction_type.value
    if transaction.transaction_type == TransactionType.INBOUND:
        return kind, "inbound", transaction.inbound_order_id
    if transaction.transaction_type == TransactionType.SAMPLE:
        return kind, "sample", transaction.sample_record_id
    if transaction.transaction_type == TransactionType.ISSUE:
        return kind, "issue", transaction.issue_order_id
    if transaction.transaction_type == TransactionType.RETURN:
        return kind, "return", transaction.return_order_id
    if transaction.return_order_id is not None:
        return kind, "return", transaction.return_order_id
    return kind, "manual", transaction.request_id


def _root_for(
    transactions: list[InventoryTransaction], **criteria: Any
) -> InventoryTransaction | None:
    matches = [
        transaction
        for transaction in transactions
        if all(getattr(transaction, key) == value for key, value in criteria.items())
    ]
    return min(matches, key=lambda item: (item.version_no, item.id)) if matches else None


def _initial_event_data(
    order: InboundOrder,
    root: InventoryTransaction | None,
    packages: list[InventoryPackage],
) -> tuple[str, list[dict]]:
    """按当前单据与包装定义重建入库事件。

    入库更正会直接修改 InboundOrder.received_at、批次包装规格和包装定义，
    因此不能再沿用历史根流水的 event_data；包装是否开封沿用历史记录，
    避免后续取样或领用造成的 opened 变化反过来改动入库事件。
    """
    stored: dict[int, dict] = {}
    if root is not None and root.event_data:
        try:
            stored = {
                int(item["package_id"]): item
                for item in json.loads(root.event_data).get("packages", [])
            }
        except (AttributeError, KeyError, TypeError, ValueError):
            stored = {}
    initial = order.order_no.startswith("INI")
    active = sorted(
        (package for package in packages if not package.is_retired),
        key=lambda item: item.package_no,
    )
    values = []
    for package in active:
        previous = stored.get(package.id)
        if previous is not None:
            opened = bool(previous.get("opened", False))
        else:
            opened = bool(package.opened) if initial else False
        values.append(
            {
                "package_id": package.id,
                "weight": format(package.initial_weight, ".3f"),
                "opened": opened,
            }
        )
    event_data = json.dumps(
        {"initial": initial, "packages": values},
        ensure_ascii=False,
        sort_keys=True,
    )
    return event_data, values


def _load_events(
    db: Session,
    material_ids: list[int],
    pending_expiry: PendingExpiry | None,
) -> tuple[list[Event], list[InventoryTransaction]]:
    transactions = list(
        db.scalars(
            select(InventoryTransaction)
            .where(InventoryTransaction.material_id.in_(material_ids))
            .options(selectinload(InventoryTransaction.package_details))
            .order_by(InventoryTransaction.id)
        ).all()
    )
    events: list[Event] = []
    inbounds = list(
        db.scalars(
            select(InboundOrder)
            .join(InventoryLot, InventoryLot.inbound_order_id == InboundOrder.id)
            .where(InventoryLot.material_id.in_(material_ids))
            .options(
                selectinload(InboundOrder.lots).selectinload(InventoryLot.packages)
            )
            .order_by(InboundOrder.id)
        ).all()
    )
    for order in inbounds:
        root = _root_for(
            transactions,
            transaction_type=TransactionType.INBOUND,
            inbound_order_id=order.id,
        )
        if root is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"入库单{order.order_no}缺少入库流水",
            )
        events.append(
            Event("INBOUND", order.received_at, order.id, order.request_id, order, root)
        )

    samples = list(
        db.scalars(
            select(SampleRecord)
            .join(InventoryLot, SampleRecord.lot_id == InventoryLot.id)
            .where(InventoryLot.material_id.in_(material_ids))
            .order_by(SampleRecord.id)
        ).all()
    )
    for sample in samples:
        root = _root_for(
            transactions,
            transaction_type=TransactionType.SAMPLE,
            sample_record_id=sample.id,
        )
        events.append(
            Event("SAMPLE", sample.sampled_at, sample.id, sample.request_id, sample, root)
        )

    issues = list(
        db.scalars(
            select(IssueOrder)
            .where(IssueOrder.material_id.in_(material_ids))
            .order_by(IssueOrder.id)
        ).all()
    )
    for issue in issues:
        if issue.issued_at is None:
            continue
        root = _root_for(
            transactions,
            transaction_type=TransactionType.ISSUE,
            issue_order_id=issue.id,
        )
        events.append(
            Event("ISSUE", issue.issued_at, issue.id, issue.request_id, issue, root)
        )

    returns = list(
        db.scalars(
            select(ReturnOrder)
            .where(ReturnOrder.material_id.in_(material_ids))
            .order_by(ReturnOrder.id)
        ).all()
    )
    for returned in returns:
        events.append(
            Event("RETURN", returned.returned_at, returned.id, returned.request_id, returned)
        )

    for transaction in transactions:
        if (
            transaction.transaction_type == TransactionType.EXPIRED
            and transaction.return_order_id is None
            and transaction.version_no == 1
        ):
            events.append(
                Event(
                    "EXPIRED",
                    transaction.occurred_at,
                    transaction.id,
                    transaction.request_id,
                    transaction,
                    transaction,
                )
            )
    if pending_expiry is not None:
        events.append(
            Event(
                "EXPIRED",
                pending_expiry.expired_at,
                0,
                pending_expiry.request_id,
                pending_expiry,
            )
        )
    return sorted(events, key=_event_sort_key), transactions


def _issue_spec(
    material_id: int,
    issue: IssueOrder,
    result: IssueResult,
) -> TransactionSpec:
    from app.services.inbounds import document_number

    lot_ids = {item.package.lot_id for item in result.items}
    return TransactionSpec(
        key=(TransactionType.ISSUE.value, "issue", issue.id),
        transaction_no=document_number("TXN"),
        request_id=issue.request_id,
        request_fingerprint=issue.request_fingerprint,
        material_id=material_id,
        transaction_type=TransactionType.ISSUE,
        lot_id=next(iter(lot_ids)) if len(lot_ids) == 1 else None,
        quantity=result.actual_weight,
        occurred_at=issue.issued_at,
        operator_id=issue.issuer_id or issue.applicant_id,
        operator_name=issue.applicant_name or issue.issuer_name or "—",
        operator_employee_id=issue.applicant_employee_id,
        recorder_name=issue.issuer_name or issue.applicant_name,
        remark=issue.remark,
        issue_order_id=issue.id,
        details=[
            DetailSpec(
                item.package.package.id,
                item.package.lot_id,
                index,
                item.weight,
            )
            for index, item in enumerate(result.items, start=1)
        ],
    )


def _derived_expired_request_id(issue: IssueOrder, returned: ReturnOrder) -> str:
    import hashlib

    digest = hashlib.sha256(
        f"{issue.order_no}:{returned.request_id}:EXPIRED".encode("utf-8")
    ).hexdigest()
    return f"EXPIRED-{digest}"


def _state_inbound_timestamp(
    package: PackageState, lots: dict[int, LotState]
) -> float:
    """先进先出排序键：优先按重放得到的入库业务时间，缺失时退回批次创建时间。"""
    marker = lots[package.lot_id].received_at or package.lot.created_at
    return _utc(marker).timestamp() if marker is not None else float("inf")


def _select_from_states(
    materials: list[Material],
    packages: dict[int, PackageState],
    lots: dict[int, LotState],
    requested_weight: Decimal,
    occurred_at: datetime,
    allowed_expired_package_ids: set[int] | None = None,
    last_returned_package: tuple[int, int] | None = None,
) -> tuple[list[SelectionItem], Decimal, Decimal]:
    requested_weight = quantize(requested_weight)
    today = _local_date(occurred_at)
    allowed_expired_package_ids = allowed_expired_package_ids or set()
    active_material_ids = {item.id for item in materials if item.is_active}
    candidates = [
        package
        for package in packages.values()
        if package.lot.material_id in active_material_ids
        and lots[package.lot_id].status == LotStatus.ACTIVE
        and package.lot.expiry_date is not None
        and (
            package.lot.expiry_date >= today
            or package.id in allowed_expired_package_ids
        )
        and package.status == PackageStatus.AVAILABLE
        and package.current_weight > ZERO
    ]
    candidates.sort(
        key=lambda package: (
            (package.lot_id, package.id) != last_returned_package,
            _state_inbound_timestamp(package, lots),
            package.lot_id,
            not package.opened,
            package.package.package_no,
            package.package.id,
        )
    )
    available = quantize(sum((item.current_weight for item in candidates), ZERO))
    items: list[SelectionItem] = []
    actual = ZERO
    for package in candidates:
        if actual >= requested_weight:
            break
        weight = quantize(package.current_weight)
        items.append(SelectionItem(package=package, weight=weight))
        actual = quantize(actual + weight)
    return items, actual, available


def simulate_material(
    db: Session,
    material_id: int,
    *,
    as_of: datetime | None = None,
    pending_expiry: PendingExpiry | None = None,
    suspend_invalid: bool = False,
) -> ReplayResult:
    material = db.get(Material, material_id)
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="原料不存在")
    materials = group_materials_for(db, material)
    material_ids = [item.id for item in materials]
    group_active = any(item.is_active for item in materials)
    packages = {
        package.id: PackageState(
            package=package,
            lot=package.lot,
            status=(
                PackageStatus.EMPTY
                if package.is_retired
                else PackageStatus.PENDING_SAMPLE
            ),
        )
        for package in db.scalars(
            select(InventoryPackage)
            .join(InventoryLot, InventoryPackage.lot_id == InventoryLot.id)
            .where(InventoryLot.material_id.in_(material_ids))
            .options(selectinload(InventoryPackage.lot))
        ).all()
    }
    lots = {
        lot.id: LotState(lot=lot)
        for lot in db.scalars(
            select(InventoryLot).where(InventoryLot.material_id.in_(material_ids))
        ).all()
    }
    for package in packages.values():
        package.lot = lots[package.lot_id].lot
    result = ReplayResult(
        material=material, materials=materials, packages=packages, lots=lots
    )
    all_events, all_transactions = _load_events(db, material_ids, pending_expiry)
    current_manual_expiries = {
        transaction.request_id
        for transaction in all_transactions
        if transaction.transaction_type == TransactionType.EXPIRED
        and transaction.return_order_id is None
        and transaction.is_current
    }
    events = (
        all_events
        if as_of is None
        else [event for event in all_events if _utc(event.occurred_at) <= _utc(as_of)]
    )
    sample_events = {
        event.source.lot_id: event for event in all_events if event.kind == "SAMPLE"
    }
    primed_samples: set[int] = set()
    last_returned_package: tuple[int, int] | None = None

    def apply_sample(sample: SampleRecord, occurred_at: datetime) -> bool:
        can_suspend = (
            suspend_invalid
            or sample.pending_reentry
            or sample.lot.inbound_order_id is None
        )

        def invalid(error_status: int, detail: str) -> bool:
            if can_suspend:
                result.pending_samples.add(sample.id)
                return False
            raise HTTPException(status_code=error_status, detail=detail)

        lot_state = lots.get(sample.lot_id)
        package = packages.get(sample.package_id)
        if (
            lot_state is None
            or package is None
            or package.lot_id != sample.lot_id
            or package.package.is_retired
            or lot_state.received_at is None
        ):
            return invalid(status.HTTP_409_CONFLICT, "取样包装或批次待补录")
        if sample.lot.expiry_date is None:
            return invalid(status.HTTP_400_BAD_REQUEST, "批次缺少有效期")
        is_packaging = (
            lot_state.lot.material.material_category == MaterialCategory.PACKAGING
        )
        weight = quantize(sample.sample_weight)
        if not is_packaging:
            if package.current_weight <= weight:
                return invalid(status.HTTP_409_CONFLICT, "指定包装余量不足，无法取样")
            package.current_weight = quantize(package.current_weight - weight)
            package.opened = True
        for item in packages.values():
            if item.lot_id == sample.lot_id and not item.package.is_retired:
                item.status = PackageStatus.AVAILABLE
        lot_state.status = LotStatus.ACTIVE
        if sample.lot.inbound_order_id is not None:
            result.inbound_statuses[sample.lot.inbound_order_id] = InboundStatus.COMPLETED
        result.pending_samples.discard(sample.id)
        key = (TransactionType.SAMPLE.value, "sample", sample.id)
        if not is_packaging:
            result.transactions[key] = TransactionSpec(
                key=key,
                transaction_no=f"TXN-SAMPLE-{sample.id}",
                request_id=sample.request_id,
                request_fingerprint=sample.request_fingerprint,
                material_id=lot_state.lot.material_id,
                transaction_type=TransactionType.SAMPLE,
                lot_id=sample.lot_id,
                quantity=weight,
                occurred_at=occurred_at,
                operator_id=sample.operator_id,
                operator_name=sample.operator_name,
                operator_employee_id=sample.operator_employee_id,
                recorder_name=sample.recorder_name,
                remark=sample.remark,
                sample_record_id=sample.id,
                details=[DetailSpec(sample.package_id, sample.lot_id, 1, weight)],
            )
        primed_samples.add(sample.id)
        if _utc(occurred_at) != _utc(sample.sampled_at):
            result.sample_times[sample.id] = occurred_at
            result.sample_adjustments.append(
                {
                    "sample_record_id": sample.id,
                    "lot_id": sample.lot_id,
                    "lot_number": lot_state.lot.lot_number,
                    "previous_sampled_at": sample.sampled_at,
                    "adjusted_sampled_at": occurred_at,
                }
            )
        return True

    def prime_pending_samples(at: datetime) -> None:
        """把登记晚于业务时点的取样前移到入库之后、业务时点之前。"""
        for lot_id, sample_event in sample_events.items():
            sample: SampleRecord = sample_event.source
            if sample.id in primed_samples:
                continue
            lot_state = lots.get(lot_id)
            if lot_state is None or lot_state.status != LotStatus.PENDING_SAMPLE:
                continue
            received = lot_state.received_at
            if received is None or _utc(received) > _utc(at):
                continue
            if _utc(sample_event.occurred_at) <= _utc(at):
                continue
            start = _utc(received)
            end = _utc(at)
            adjusted = start + (end - start) / 2 if end > start else start
            apply_sample(sample, adjusted)

    for event in events:
        if event.kind == "INBOUND":
            order: InboundOrder = event.source
            lot = next(lot for lot in order.lots if lot.id in lots)
            lot_state = lots[lot.id]
            lot_state.received_at = event.occurred_at
            initial = order.order_no.startswith("INI")
            inbound_event_data, package_values = _initial_event_data(
                order, event.root, list(lot.packages)
            )
            by_id = {
                package.id: package
                for package in packages.values()
                if package.lot_id == lot.id
            }
            details = []
            for index, value in enumerate(package_values, start=1):
                package = by_id.get(value["package_id"])
                if package is None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=f"入库单{order.order_no}的包装明细无效",
                    )
                weight = quantize(Decimal(str(value["weight"])))
                package.current_weight = weight
                package.opened = bool(value.get("opened", False))
                details.append(DetailSpec(package.package.id, lot.id, index, weight))
            expired = lot.expiry_date is not None and _local_date(event.occurred_at) > lot.expiry_date
            if initial:
                lot_state.status = LotStatus.CLOSED if expired else LotStatus.ACTIVE
                package_status = PackageStatus.EXPIRED if expired else PackageStatus.AVAILABLE
                result.inbound_statuses[order.id] = InboundStatus.COMPLETED
            else:
                lot_state.status = LotStatus.PENDING_SAMPLE
                package_status = PackageStatus.PENDING_SAMPLE
                result.inbound_statuses[order.id] = InboundStatus.PENDING_SAMPLE
            active_package_ids = {detail.package_id for detail in details}
            for package in by_id.values():
                if package.package.is_retired and package.id not in active_package_ids:
                    package.current_weight = ZERO
                    package.status = PackageStatus.EMPTY
                else:
                    package.status = package_status
            result.transactions[(TransactionType.INBOUND.value, "inbound", order.id)] = TransactionSpec(
                key=(TransactionType.INBOUND.value, "inbound", order.id),
                transaction_no=event.root.transaction_no,
                request_id=order.request_id,
                request_fingerprint=order.request_fingerprint,
                material_id=lot.material_id,
                transaction_type=TransactionType.INBOUND,
                lot_id=lot.id,
                quantity=quantize(sum((detail.weight for detail in details), ZERO)),
                occurred_at=event.occurred_at,
                operator_id=order.operator_id,
                operator_name=order.operator_name,
                operator_employee_id=order.operator_employee_id,
                recorder_name=order.recorder_name,
                remark=order.remark,
                inbound_order_id=order.id,
                details=details,
                event_data=inbound_event_data,
            )
            continue

        if event.kind == "SAMPLE":
            sample: SampleRecord = event.source
            if sample.id in primed_samples:
                continue
            lot_state = lots.get(sample.lot_id)
            if lot_state is None or lot_state.received_at is None:
                if (
                    suspend_invalid
                    or sample.pending_reentry
                    or sample.lot.inbound_order_id is None
                ):
                    result.pending_samples.add(sample.id)
                    continue
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="取样时间不能早于入库时间",
                )
            if _utc(event.occurred_at) < _utc(lot_state.received_at):
                if suspend_invalid or sample.pending_reentry:
                    result.pending_samples.add(sample.id)
                    continue
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="取样时间不能早于入库时间",
                )
            apply_sample(sample, sample.sampled_at)
            continue

        if event.kind == "ISSUE":
            issue: IssueOrder = event.source
            can_suspend = suspend_invalid or issue.pending_reentry

            def suspend_issue() -> None:
                result.issues[issue.id] = IssueResult(
                    order=issue,
                    actual_weight=ZERO,
                    expected_return_weight=ZERO,
                    items=[],
                    status=IssueStatus.PENDING,
                    pending_reentry=True,
                )

            prime_pending_samples(event.occurred_at)
            if not group_active:
                if can_suspend:
                    suspend_issue()
                    continue
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail="停用原料不能领用"
                )
            allowed_expired = (
                {detail.package_id for detail in event.root.package_details}
                if event.root is not None
                else set()
            )
            items, actual, _ = _select_from_states(
                result.materials,
                packages,
                lots,
                issue.requested_weight,
                event.occurred_at,
                allowed_expired,
                last_returned_package,
            )
            if actual < quantize(issue.requested_weight):
                if can_suspend:
                    suspend_issue()
                    continue
                shortage = quantize(quantize(issue.requested_weight) - actual)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"历史时点可用库存不足，缺口{shortage}kg",
                )
            expected = quantize(actual - quantize(issue.requested_weight))
            issue_result = IssueResult(
                order=issue,
                actual_weight=actual,
                expected_return_weight=expected,
                items=items,
                status=IssueStatus.ISSUED if expected > ZERO else IssueStatus.CLOSED,
                closed_at=None if expected > ZERO else event.occurred_at,
            )
            result.issues[issue.id] = issue_result
            for item in items:
                item.package.current_weight = ZERO
                item.package.status = (
                    PackageStatus.ISSUED if expected > ZERO else PackageStatus.EMPTY
                )
            result.transactions[(TransactionType.ISSUE.value, "issue", issue.id)] = _issue_spec(
                issue.material_id, issue, issue_result
            )
            continue

        if event.kind == "RETURN":
            returned: ReturnOrder = event.source
            if returned.issue_order_id is None:
                result.pending_returns.add(returned.id)
                continue
            issue_result = result.issues.get(returned.issue_order_id)
            can_suspend = (
                suspend_invalid
                or returned.pending_reentry
                or bool(issue_result and issue_result.pending_reentry)
            )
            if issue_result is None or issue_result.pending_reentry:
                if can_suspend:
                    result.pending_returns.add(returned.id)
                    continue
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退料时间不能早于领用时间",
                )
            if _utc(event.occurred_at) < _utc(issue_result.order.issued_at):
                if can_suspend:
                    result.pending_returns.add(returned.id)
                    continue
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退料时间不能早于领用时间",
                )
            expected_return = issue_result.expected_return_weight
            if expected_return <= ZERO:
                issue_result.returned_weight = ZERO
                issue_result.status = IssueStatus.CLOSED
                issue_result.closed_at = issue_result.order.issued_at
                result.pending_returns.discard(returned.id)
                continue
            weight = expected_return
            if returned.weight_overridden:
                weight = quantize(returned.return_weight)
                if weight > expected_return:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="退料数量超过当前应退数量，请先更正或删除退料单",
                    )
            if not issue_result.items:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail="领用流水缺少有效包装明细"
                )
            last = issue_result.items[-1].package
            for item in issue_result.items:
                item.package.status = PackageStatus.EMPTY
            expired = (
                last.lot.expiry_date is not None
                and _local_date(event.occurred_at) > last.lot.expiry_date
            )
            last.current_weight = weight
            last.opened = True
            last.status = PackageStatus.EXPIRED if expired else PackageStatus.AVAILABLE
            last_returned_package = (last.lot_id, last.id)
            issue_result.returned_weight = weight
            issue_result.status = IssueStatus.CLOSED
            issue_result.closed_at = event.occurred_at
            result.pending_returns.discard(returned.id)
            key = (TransactionType.RETURN.value, "return", returned.id)
            from app.services.inbounds import document_number

            result.transactions[key] = TransactionSpec(
                key=key,
                transaction_no=document_number("TXN"),
                request_id=returned.request_id,
                request_fingerprint=returned.request_fingerprint,
                material_id=returned.material_id,
                transaction_type=TransactionType.RETURN,
                lot_id=last.lot_id,
                quantity=weight,
                occurred_at=returned.returned_at,
                operator_id=returned.operator_id,
                operator_name=returned.operator_name,
                operator_employee_id=returned.operator_employee_id,
                recorder_name=returned.recorder_name,
                remark=returned.remark,
                return_order_id=returned.id,
                details=[DetailSpec(last.package.id, last.lot_id, 1, weight)],
            )
            if expired:
                expired_key = (TransactionType.EXPIRED.value, "return", returned.id)
                result.transactions[expired_key] = TransactionSpec(
                    key=expired_key,
                    transaction_no=document_number("TXN"),
                    request_id=_derived_expired_request_id(issue_result.order, returned),
                    request_fingerprint=returned.request_fingerprint,
                    material_id=returned.material_id,
                    transaction_type=TransactionType.EXPIRED,
                    lot_id=last.lot_id,
                    quantity=weight,
                    occurred_at=returned.returned_at,
                    operator_id=returned.operator_id,
                    operator_name=returned.operator_name,
                    operator_employee_id=returned.operator_employee_id,
                    recorder_name=returned.recorder_name,
                    remark="退料余料包装已过期",
                    return_order_id=returned.id,
                    details=[DetailSpec(last.package.id, last.lot_id, 1, weight)],
                )
            continue

        pending = event.source if isinstance(event.source, PendingExpiry) else None
        transaction = event.root if pending is None else None
        lot_id = pending.lot_id if pending is not None else transaction.lot_id
        can_suspend = suspend_invalid or (
            pending is None and transaction.request_id not in current_manual_expiries
        )
        lot_state = lots.get(lot_id)
        if lot_state is None:
            if can_suspend:
                continue
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="批次不存在")
        lot = lot_state.lot
        if lot.expiry_date is None or _local_date(event.occurred_at) <= lot.expiry_date:
            if can_suspend:
                continue
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="批次尚未过期，不能执行过期处理"
            )
        candidates = [
            package
            for package in packages.values()
            if package.lot_id == lot_id
            and package.status in (PackageStatus.AVAILABLE, PackageStatus.PENDING_SAMPLE)
            and package.current_weight > ZERO
        ]
        candidates.sort(key=lambda item: (item.package.package_no, item.package.id))
        if not candidates:
            if can_suspend:
                continue
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="该批次无待处理库存"
            )
        total = quantize(sum((package.current_weight for package in candidates), ZERO))
        details = [
            DetailSpec(package.package.id, lot_id, index, package.current_weight)
            for index, package in enumerate(candidates, start=1)
        ]
        for package in candidates:
            package.status = PackageStatus.EXPIRED
        if not any(
            package.lot_id == lot_id
            and package.status == PackageStatus.AVAILABLE
            and package.current_weight > ZERO
            for package in packages.values()
        ):
            lot_state.status = LotStatus.CLOSED
        key = (
            (TransactionType.EXPIRED.value, "manual", pending.request_id)
            if pending is not None
            else (TransactionType.EXPIRED.value, "manual", transaction.request_id)
        )
        from app.services.inbounds import document_number

        result.transactions[key] = TransactionSpec(
            key=key,
            transaction_no=transaction.transaction_no if transaction else document_number("TXN"),
            request_id=pending.request_id if pending else transaction.request_id,
            request_fingerprint=pending.fingerprint if pending else transaction.request_fingerprint,
            material_id=lot.material_id,
            transaction_type=TransactionType.EXPIRED,
            lot_id=lot_id,
            quantity=total,
            occurred_at=event.occurred_at,
            operator_id=pending.operator.id if pending else transaction.operator_id,
            operator_name=(
                (pending.operator_name or pending.operator.full_name)
                if pending
                else transaction.operator_name
            ),
            operator_employee_id=(
                pending.operator_employee_id if pending else transaction.operator_employee_id
            ),
            recorder_name=(
                pending.operator.full_name if pending else transaction.recorder_name
            ),
            remark=pending.remark if pending else transaction.remark,
            details=details,
        )
    if as_of is not None:
        prime_pending_samples(as_of)
    result.last_returned_package = last_returned_package
    return result


def _signature(spec: TransactionSpec) -> tuple:
    return (
        spec.transaction_type,
        spec.lot_id,
        quantize(spec.quantity),
        _utc(spec.occurred_at),
        spec.operator_id,
        spec.operator_name,
        spec.operator_employee_id,
        spec.recorder_name,
        spec.remark,
        spec.inbound_order_id,
        spec.sample_record_id,
        spec.issue_order_id,
        spec.return_order_id,
        tuple(
            (
                detail.package_id,
                detail.lot_id,
                detail.sequence_no,
                quantize(detail.weight),
            )
            for detail in spec.details
        ),
    )


def _existing_signature(transaction: InventoryTransaction) -> tuple:
    return (
        transaction.transaction_type,
        transaction.lot_id,
        quantize(transaction.quantity),
        _utc(transaction.occurred_at),
        transaction.operator_id,
        transaction.operator_name,
        transaction.operator_employee_id,
        transaction.recorder_name,
        transaction.remark,
        transaction.inbound_order_id,
        transaction.sample_record_id,
        transaction.issue_order_id,
        transaction.return_order_id,
        tuple(
            (
                detail.package_id,
                detail.lot_id,
                detail.sequence_no,
                quantize(detail.weight),
            )
            for detail in sorted(
                transaction.package_details, key=lambda item: item.sequence_no
            )
        ),
    )


def _new_version(spec: TransactionSpec) -> InventoryTransaction:
    return InventoryTransaction(
        transaction_no=spec.transaction_no,
        request_id=spec.request_id,
        request_fingerprint=spec.request_fingerprint,
        material_id=spec.material_id,
        transaction_type=spec.transaction_type,
        action_code=spec.transaction_type.value,
        lot_id=spec.lot_id,
        quantity=spec.quantity,
        occurred_at=spec.occurred_at,
        operator_id=spec.operator_id,
        operator_name=spec.operator_name,
        operator_employee_id=spec.operator_employee_id,
        recorder_name=spec.recorder_name,
        inbound_order_id=spec.inbound_order_id,
        sample_record_id=spec.sample_record_id,
        issue_order_id=spec.issue_order_id,
        return_order_id=spec.return_order_id,
        remark=spec.remark,
        event_data=spec.event_data,
        version_no=1,
        is_current=True,
    )


def apply_replay(
    db: Session,
    result: ReplayResult,
    transactions: list[InventoryTransaction],
    replay_run: ReplayRun,
) -> None:
    grouped: dict[tuple, list[InventoryTransaction]] = {}
    for transaction in transactions:
        grouped.setdefault(_transaction_key(transaction), []).append(transaction)
    desired_keys = set(result.transactions)
    for key, versions in grouped.items():
        if key not in desired_keys:
            for transaction in versions:
                if transaction.is_current:
                    transaction.is_current = False
    db.flush()

    for key, spec in result.transactions.items():
        versions = grouped.get(key, [])
        current = next((item for item in versions if item.is_current), None)
        if current is not None and _existing_signature(current) == _signature(spec):
            continue
        for transaction in versions:
            if transaction.is_current:
                transaction.is_current = False
        db.flush()
        latest = max(versions, key=lambda item: item.version_no) if versions else None
        transaction = _new_version(spec)
        if latest is not None:
            transaction.root_transaction_id = latest.root_transaction_id or latest.id
            transaction.version_no = latest.version_no + 1
            transaction.transaction_no = latest.transaction_no
            transaction.request_id = latest.request_id
        transaction.replay_run_id = replay_run.id
        db.add(transaction)
        db.flush()
        if transaction.root_transaction_id is None:
            transaction.root_transaction_id = transaction.id
        transaction.package_details = [
            InventoryTransactionPackage(
                package_id=detail.package_id,
                lot_id=detail.lot_id,
                sequence_no=detail.sequence_no,
                weight=detail.weight,
            )
            for detail in spec.details
        ]
        db.flush()

    for package_id, state in result.packages.items():
        package = db.get(InventoryPackage, package_id)
        package.current_weight = state.current_weight
        package.opened = state.opened
        package.status = state.status
    for lot_id, state in result.lots.items():
        db.get(InventoryLot, lot_id).status = state.status
    for order_id, order_status in result.inbound_statuses.items():
        db.get(InboundOrder, order_id).status = order_status
    for issue_id, issue_result in result.issues.items():
        issue = db.get(IssueOrder, issue_id)
        issue.actual_weight = issue_result.actual_weight
        issue.expected_return_weight = issue_result.expected_return_weight
        issue.returned_weight = issue_result.returned_weight
        issue.status = issue_result.status
        issue.closed_at = issue_result.closed_at
        issue.pending_reentry = issue_result.pending_reentry
    result_material_ids = [item.id for item in result.materials] or [result.material.id]
    returns = list(
        db.scalars(
            select(ReturnOrder).where(ReturnOrder.material_id.in_(result_material_ids))
        ).all()
    )
    for returned in returns:
        returned.pending_reentry = returned.id in result.pending_returns
        spec = result.transactions.get((TransactionType.RETURN.value, "return", returned.id))
        if spec is not None:
            returned.return_weight = spec.quantity
            returned.lot_id = spec.lot_id
    samples = list(
        db.scalars(
            select(SampleRecord)
            .join(InventoryLot, SampleRecord.lot_id == InventoryLot.id)
            .where(InventoryLot.material_id.in_(result_material_ids))
        ).all()
    )
    for sample in samples:
        sample.pending_reentry = sample.id in result.pending_samples
    for sample_id, occurred_at in result.sample_times.items():
        sample = db.get(SampleRecord, sample_id)
        if sample is not None:
            sample.sampled_at = occurred_at
    db.flush()


def replay_material(
    db: Session,
    material_id: int,
    request_id: str,
    *,
    pending_expiry: PendingExpiry | None = None,
    suspend_invalid: bool = False,
) -> ReplayResult:
    lock_material(db, material_id)
    result = simulate_material(
        db,
        material_id,
        pending_expiry=pending_expiry,
        suspend_invalid=suspend_invalid,
    )
    _, transactions = _load_events(
        db, [item.id for item in result.materials], None
    )
    run = ReplayRun(material_id=material_id, request_id=request_id)
    db.add(run)
    db.flush()
    apply_replay(db, result, transactions, run)
    return result


@dataclass
class PackageView:
    id: int
    package_no: int
    lot_id: int
    lot: InventoryLot
    current_weight: Decimal
    opened: bool
    status: PackageStatus


def historical_issue_plan(
    db: Session,
    material_id: int,
    requested_weight: Decimal,
    issued_at: datetime,
) -> IssuePlan:
    result = simulate_material(db, material_id, as_of=issued_at)
    items, actual, available = _select_from_states(
        result.materials,
        result.packages,
        result.lots,
        requested_weight,
        issued_at,
        last_returned_package=result.last_returned_package,
    )
    views = [
        IssueSelectionItem(
            package=PackageView(
                id=item.package.package.id,
                package_no=item.package.package.package_no,
                lot_id=item.package.lot_id,
                lot=item.package.lot,
                current_weight=item.weight,
                opened=item.package.opened,
                status=item.package.status,
            ),
            weight=item.weight,
        )
        for item in items
    ]
    requested = quantize(requested_weight)
    expected = quantize(actual - requested) if actual > requested else ZERO
    shortage = quantize(requested - actual) if actual < requested else ZERO
    return IssuePlan(
        material=result.material,
        requested_weight=requested,
        total_available_weight=available,
        actual_weight=actual,
        expected_return_weight=expected,
        shortage_weight=shortage,
        can_issue=any(item.is_active for item in result.materials) and actual >= requested,
        items=views,
        sample_adjustments=tuple(result.sample_adjustments),
    )
