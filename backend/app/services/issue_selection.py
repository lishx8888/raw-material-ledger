from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.enums import LotStatus, PackageStatus, TransactionType
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import InventoryTransaction
from app.services.inbounds import QUANTUM, business_now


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
    db: Session, material_id: int
) -> tuple[int, int] | None:
    transactions = list(
        db.scalars(
            select(InventoryTransaction)
            .where(
                InventoryTransaction.material_id == material_id,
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

    statement = (
        select(InventoryPackage)
        .join(InventoryPackage.lot)
        .join(InventoryLot.material)
        .options(joinedload(InventoryPackage.lot))
        .where(
            Material.id == material_id,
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
    last_return = last_returned_package(db, material_id)
    candidates.sort(
        key=lambda package: (
            (package.lot_id, package.id) != last_return,
            package.lot.expiry_date,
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
        can_issue=material.is_active and actual >= requested_weight,
        items=items,
    )
