from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.enums import IssueStatus, LotStatus, PackageStatus
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import IssueOrder
from app.schemas.material import MaterialResponse
from app.schemas.stock import (
    StockLotResponse,
    StockPackageResponse,
    StockSummaryResponse,
)
from app.services.issue_selection import ZERO, quantize


STOCK_PACKAGE_STATUSES = (
    PackageStatus.AVAILABLE,
    PackageStatus.PENDING_SAMPLE,
    PackageStatus.EXPIRED,
)


def package_stock_weights(packages: list[InventoryPackage]) -> dict[PackageStatus, Decimal]:
    weights = {status: ZERO for status in STOCK_PACKAGE_STATUSES}
    for package in packages:
        if not package.is_retired and package.status in weights:
            weights[package.status] = quantize(
                weights[package.status] + package.current_weight
            )
    return weights


def list_stock_summary(
    db: Session, material_id: int | None = None
) -> list[StockSummaryResponse]:
    material_statement = select(Material)
    if material_id is not None:
        material_statement = material_statement.where(Material.id == material_id)
    materials = list(db.scalars(material_statement.order_by(Material.id)).all())
    material_ids = [material.id for material in materials]
    if not material_ids:
        return []

    package_rows = db.execute(
        select(
            InventoryLot.material_id,
            InventoryPackage.status,
            func.sum(InventoryPackage.current_weight),
        )
        .join(InventoryLot, InventoryPackage.lot_id == InventoryLot.id)
        .where(
            InventoryLot.material_id.in_(material_ids),
            InventoryPackage.is_retired.is_(False),
        )
        .group_by(InventoryLot.material_id, InventoryPackage.status)
    ).all()
    package_weights = {
        (row.material_id, row.status): quantize(row[2] or ZERO)
        for row in package_rows
    }
    issue_rows = db.execute(
        select(
            IssueOrder.material_id,
            func.sum(IssueOrder.actual_weight - IssueOrder.returned_weight),
        )
        .where(
            IssueOrder.material_id.in_(material_ids),
            IssueOrder.status != IssueStatus.CLOSED,
            IssueOrder.pending_reentry.is_(False),
            IssueOrder.actual_weight > IssueOrder.returned_weight,
        )
        .group_by(IssueOrder.material_id)
    ).all()
    issued_weights = {
        row[0]: quantize(row[1] or ZERO)
        for row in issue_rows
    }

    result = []
    for material in materials:
        available = package_weights.get((material.id, PackageStatus.AVAILABLE), ZERO)
        pending = package_weights.get((material.id, PackageStatus.PENDING_SAMPLE), ZERO)
        expired = package_weights.get((material.id, PackageStatus.EXPIRED), ZERO)
        issued = issued_weights.get(material.id, ZERO)
        result.append(
            StockSummaryResponse(
                material=MaterialResponse.model_validate(material),
                available_weight=available,
                pending_sample_weight=pending,
                issued_unreturned_weight=issued,
                expired_weight=expired,
                total_weight=quantize(available + pending + expired + issued),
            )
        )
    return result


def serialize_stock_lot(lot: InventoryLot) -> StockLotResponse:
    weights = package_stock_weights(list(lot.packages))
    return StockLotResponse(
        id=lot.id,
        lot_number=lot.lot_number,
        status=lot.status,
        package_weight=lot.package_weight,
        supplier=lot.supplier,
        production_date=lot.production_date,
        expiry_date=lot.expiry_date,
        material=MaterialResponse.model_validate(lot.material),
        available_weight=weights[PackageStatus.AVAILABLE],
        pending_sample_weight=weights[PackageStatus.PENDING_SAMPLE],
        expired_weight=weights[PackageStatus.EXPIRED],
        stock_weight=quantize(sum(weights.values(), ZERO)),
        package_count=sum(not package.is_retired for package in lot.packages),
    )


def list_stock_lots(
    db: Session,
    material_id: int | None = None,
    lot_id: int | None = None,
    lot_number: str | None = None,
    status: LotStatus | None = None,
) -> list[StockLotResponse]:
    statement = select(InventoryLot).options(
        selectinload(InventoryLot.material), selectinload(InventoryLot.packages)
    )
    if material_id is not None:
        statement = statement.where(InventoryLot.material_id == material_id)
    if lot_id is not None:
        statement = statement.where(InventoryLot.id == lot_id)
    if lot_number and lot_number.strip():
        statement = statement.where(InventoryLot.lot_number.contains(lot_number.strip()))
    if status is not None:
        statement = statement.where(InventoryLot.status == status)
    lots = db.scalars(statement.order_by(InventoryLot.id.desc())).all()
    return [serialize_stock_lot(lot) for lot in lots]


def list_stock_packages(
    db: Session,
    material_id: int | None = None,
    lot_id: int | None = None,
    lot_number: str | None = None,
    status: PackageStatus | None = None,
) -> list[StockPackageResponse]:
    statement = (
        select(InventoryPackage)
        .join(InventoryPackage.lot)
        .options(joinedload(InventoryPackage.lot).joinedload(InventoryLot.material))
        .where(InventoryPackage.is_retired.is_(False))
    )
    if material_id is not None:
        statement = statement.where(InventoryLot.material_id == material_id)
    if lot_id is not None:
        statement = statement.where(InventoryPackage.lot_id == lot_id)
    if lot_number and lot_number.strip():
        statement = statement.where(InventoryLot.lot_number.contains(lot_number.strip()))
    if status is not None:
        statement = statement.where(InventoryPackage.status == status)
    packages = db.scalars(
        statement.order_by(InventoryLot.id, InventoryPackage.package_no)
    ).all()
    return [
        StockPackageResponse(
            id=package.id,
            package_no=package.package_no,
            lot_id=package.lot_id,
            lot_number=package.lot.lot_number,
            expiry_date=package.lot.expiry_date,
            material=MaterialResponse.model_validate(package.lot.material),
            initial_weight=package.initial_weight,
            current_weight=package.current_weight,
            opened=package.opened,
            status=package.status,
        )
        for package in packages
    ]
