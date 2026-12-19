from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.enums import LotStatus, PackageStatus, TransactionType
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import InventoryTransaction
from app.services.inbounds import QUANTUM, business_now
from app.services.material_groups import group_materials_for


ZERO = Decimal("0.000")


def quantize(value: Decimal) -> Decimal:
    return value.quantize(QUANTUM)


@dataclass(frozen=True)
class IssueSelectionItem:
    package: InventoryPackage
    weight: Decimal


@dataclass(frozen=True)
class IssuePlan:
    material: Material
    requested_weight: Decimal
    total_available_weight: Decimal
    actual_weight: Decimal
    expected_return_weight: Decimal
    shortage_weight: Decimal
    can_issue: bool
    items: list[IssueSelectionItem]
    sample_adjustments: tuple = ()


def last_returned_package(
    db: Session, material_ids: list[int]
) -> tuple[int, int] | None:
    transactions = list(
        db.scalars(
            select(InventoryTransaction)
            .where(
                InventoryTransaction.material_id.in_(material_ids),
                InventoryTransaction.transaction_type == TransactionType.RETURN,
                InventoryTransaction.is_current.is_(True),
            )
            .options(selectinload(InventoryTransaction.package_details))
            .order_by(
                InventoryTransaction.occurred_at.desc(),
                InventoryTransaction.id.desc(),
            )
        ).all()
    )
    for transaction in transactions:
        details = sorted(
            transaction.package_details, key=lambda item: item.sequence_no
        )
        for detail in reversed(details):
            if detail.package_id is not None and detail.lot_id is not None:
                return detail.lot_id, detail.package_id
    return None


def _lot_inbound_timestamp(package: InventoryPackage) -> float:
    """先进先出排序键：优先按入库业务时间，缺失时退回批次创建时间。"""
    order = package.lot.inbound_order
    received_at = order.received_at if order is not None else None
    marker = received_at or package.lot.created_at
    return marker.timestamp() if marker is not None else float("inf")


def build_issue_plan(
    db: Session,
    material_id: int,
    requested_weight: Decimal,
    lock: bool = False,
) -> IssuePlan:
    requested_weight = quantize(requested_weight)
    material = db.get(Material, material_id)
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="原料不存在")
    members = group_materials_for(db, material)
    material_ids = [item.id for item in members]

    statement = (
        select(InventoryPackage)
        .join(InventoryPackage.lot)
        .join(InventoryLot.material)
        .options(
            joinedload(InventoryPackage.lot).joinedload(InventoryLot.inbound_order),
            joinedload(InventoryPackage.lot).joinedload(InventoryLot.material),
        )
        .where(
            Material.id.in_(material_ids),
            Material.is_active.is_(True),
            InventoryLot.status == LotStatus.ACTIVE,
            InventoryLot.expiry_date >= business_now().date(),
            InventoryPackage.status == PackageStatus.AVAILABLE,
            InventoryPackage.current_weight > ZERO,
        )
    )
    if lock:
        statement = statement.with_for_update()
    candidates = list(db.scalars(statement).all())
    last_return = last_returned_package(db, material_ids)
    candidates.sort(
        key=lambda package: (
            (package.lot_id, package.id) != last_return,
            _lot_inbound_timestamp(package),
            package.lot_id,
            not package.opened,
            package.package_no,
            package.id,
        )
    )
    total_available = quantize(
        sum((package.current_weight for package in candidates), ZERO)
    )

    items: list[IssueSelectionItem] = []
    actual = ZERO
    for package in candidates:
        if actual >= requested_weight:
            break
        weight = quantize(package.current_weight)
        items.append(IssueSelectionItem(package=package, weight=weight))
        actual = quantize(actual + weight)
    expected_return = (
        quantize(actual - requested_weight) if actual > requested_weight else ZERO
    )
    shortage = (
        quantize(requested_weight - actual) if actual < requested_weight else ZERO
    )
    return IssuePlan(
        material=material,
        requested_weight=requested_weight,
        total_available_weight=total_available,
        actual_weight=actual,
        expected_return_weight=expected_return,
        shortage_weight=shortage,
        can_issue=any(item.is_active for item in members) and actual >= requested_weight,
        items=items,
    )
