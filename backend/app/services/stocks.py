from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.models.enums import IssueStatus, LotStatus, PackageStatus
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import IssueOrder, ReturnOrder
from app.schemas.material import MaterialResponse
from app.schemas.stock import (
    IssuablePackageResponse,
    StockLotResponse,
    StockPackageResponse,
    StockSummaryResponse,
)
from app.services.inbounds import business_now
from app.services.issue_selection import (
    ZERO,
    _lot_inbound_timestamp,
    last_returned_package,
    quantize,
)
from app.services.material_groups import material_name_key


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


def _summary_series(
    db: Session, material_ids: list[int]
) -> tuple[dict[tuple[int, PackageStatus], Decimal], dict[int, Decimal]]:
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
    issued_weights = {row[0]: quantize(row[1] or ZERO) for row in issue_rows}
    return package_weights, issued_weights


def _summary_item(
    members: list[Material],
    package_weights: dict[tuple[int, PackageStatus], Decimal],
    issued_weights: dict[int, Decimal],
) -> StockSummaryResponse:
    available = ZERO
    pending = ZERO
    expired = ZERO
    issued = ZERO
    for material in members:
        available = quantize(
            available
            + package_weights.get((material.id, PackageStatus.AVAILABLE), ZERO)
        )
        pending = quantize(
            pending
            + package_weights.get((material.id, PackageStatus.PENDING_SAMPLE), ZERO)
        )
        expired = quantize(
            expired
            + package_weights.get((material.id, PackageStatus.EXPIRED), ZERO)
        )
        issued = quantize(issued + issued_weights.get(material.id, ZERO))
    return StockSummaryResponse(
        material=MaterialResponse.model_validate(members[0]),
        members=[MaterialResponse.model_validate(item) for item in members],
        available_weight=available,
        pending_sample_weight=pending,
        issued_unreturned_weight=issued,
        expired_weight=expired,
        total_weight=quantize(available + pending + expired + issued),
    )


def list_stock_summary(
    db: Session, material_id: int | None = None, group_by: str = "material"
) -> list[StockSummaryResponse]:
    if group_by == "name":
        materials = list(db.scalars(select(Material).order_by(Material.id)).all())
        if material_id is not None:
            target = next((item for item in materials if item.id == material_id), None)
            if target is None:
                return []
            target_key = material_name_key(target.name)
            materials = [
                item
                for item in materials
                if material_name_key(item.name) == target_key
            ]
        if not materials:
            return []
        groups: dict[str, list[Material]] = {}
        for material in materials:
            groups.setdefault(material_name_key(material.name), []).append(material)
        package_weights, issued_weights = _summary_series(
            db, [material.id for material in materials]
        )
        return [
            _summary_item(members, package_weights, issued_weights)
            for members in groups.values()
        ]
    material_statement = select(Material)
    if material_id is not None:
        material_statement = material_statement.where(Material.id == material_id)
    materials = list(db.scalars(material_statement.order_by(Material.id)).all())
    if not materials:
        return []
    package_weights, issued_weights = _summary_series(
        db, [material.id for material in materials]
    )
    return [
        _summary_item([material], package_weights, issued_weights)
        for material in materials
    ]


def serialize_stock_lot(lot: InventoryLot) -> StockLotResponse:
    weights = package_stock_weights(list(lot.packages))
    return StockLotResponse(
        id=lot.id,
        lot_number=lot.lot_number,
        pending_reentry=lot.inbound_order_id is None,
        pending_order_no=lot.pending_order_no,
        status=lot.status,
        package_weight=lot.package_weight,
        packaging_mode=lot.packaging_mode,
        received_at=lot.inbound_order.received_at if lot.inbound_order is not None else None,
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


def _last_return_summary(
    db: Session, material_ids: list[int]
) -> tuple[Decimal, str, date | None] | None:
    """返回同名称原料组最近一次有效退料的退料量、批号与有效期。"""
    row = db.execute(
        select(
            ReturnOrder.return_weight,
            InventoryLot.lot_number,
            InventoryLot.expiry_date,
        )
        .join(InventoryLot, ReturnOrder.lot_id == InventoryLot.id)
        .where(
            ReturnOrder.material_id.in_(material_ids),
            ReturnOrder.pending_reentry.is_(False),
        )
        .order_by(ReturnOrder.returned_at.desc(), ReturnOrder.id.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    return quantize(row[0]), row[1], row[2]


def list_issuable_packages(db: Session) -> list[IssuablePackageResponse]:
    """按实际领用顺序列出当前可领用的完整包装。

    同一原料名称组内：上次退料包装优先，其后按批次入库时间先进先出，
    同批次内已开封包装优先；只包含启用原料、可领用未过期批次上的可用包装。
    """
    packages = list(
        db.scalars(
            select(InventoryPackage)
            .join(InventoryPackage.lot)
            .join(InventoryLot.material)
            .options(
                joinedload(InventoryPackage.lot).joinedload(
                    InventoryLot.inbound_order
                ),
                joinedload(InventoryPackage.lot).joinedload(InventoryLot.material),
            )
            .where(
                Material.is_active.is_(True),
                InventoryLot.status == LotStatus.ACTIVE,
                InventoryLot.expiry_date.is_not(None),
                InventoryLot.expiry_date >= business_now().date(),
                InventoryPackage.status == PackageStatus.AVAILABLE,
                InventoryPackage.is_retired.is_(False),
                InventoryPackage.current_weight > ZERO,
            )
        ).all()
    )
    groups: dict[str, list[InventoryPackage]] = {}
    group_material_ids: dict[str, set[int]] = {}
    for package in packages:
        key = material_name_key(package.lot.material.name)
        groups.setdefault(key, []).append(package)
        group_material_ids.setdefault(key, set()).add(package.lot.material_id)
    result: list[IssuablePackageResponse] = []
    for key in sorted(groups):
        group = groups[key]
        last_return = last_returned_package(
            db, sorted(group_material_ids[key])
        )
        last_return_summary = _last_return_summary(
            db, sorted(group_material_ids[key])
        )
        group.sort(
            key=lambda package: (
                (package.lot_id, package.id) != last_return,
                _lot_inbound_timestamp(package),
                package.lot_id,
                not package.opened,
                package.package_no,
                package.id,
            )
        )
        for package in group:
            lot = package.lot
            material = lot.material
            order = lot.inbound_order
            result.append(
                IssuablePackageResponse(
                    material_id=material.id,
                    material_code=material.code,
                    material_name=material.name,
                    supplier=lot.supplier or material.supplier,
                    unit=material.unit,
                    lot_id=lot.id,
                    lot_number=lot.lot_number,
                    received_at=order.received_at if order is not None else None,
                    expiry_date=lot.expiry_date,
                    packaging_mode=lot.packaging_mode,
                    package_weight=lot.package_weight,
                    lot_status=lot.status,
                    package_id=package.id,
                    package_no=package.package_no,
                    current_weight=quantize(package.current_weight),
                    opened=package.opened,
                    is_last_returned=last_return is not None
                    and (lot.id, package.id) == last_return,
                    last_return_weight=(
                        last_return_summary[0]
                        if last_return_summary is not None
                        else None
                    ),
                    last_return_lot_number=(
                        last_return_summary[1]
                        if last_return_summary is not None
                        else None
                    ),
                    last_return_expiry_date=(
                        last_return_summary[2]
                        if last_return_summary is not None
                        else None
                    ),
                )
            )
    return result


def list_stock_lots(
    db: Session,
    material_id: int | None = None,
    lot_id: int | None = None,
    lot_number: str | None = None,
    status: LotStatus | None = None,
    material_name: str | None = None,
) -> list[StockLotResponse]:
    statement = select(InventoryLot).options(
        selectinload(InventoryLot.material),
        selectinload(InventoryLot.packages),
        selectinload(InventoryLot.inbound_order),
    )
    if material_id is not None:
        statement = statement.where(InventoryLot.material_id == material_id)
    if material_name and material_name.strip():
        statement = statement.join(InventoryLot.material).where(
            func.lower(func.trim(Material.name)) == material_name_key(material_name)
        )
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
    material_name: str | None = None,
) -> list[StockPackageResponse]:
    statement = (
        select(InventoryPackage)
        .join(InventoryPackage.lot)
        .options(joinedload(InventoryPackage.lot).joinedload(InventoryLot.material))
        .where(InventoryPackage.is_retired.is_(False))
    )
    if material_id is not None:
        statement = statement.where(InventoryLot.material_id == material_id)
    if material_name and material_name.strip():
        statement = statement.join(InventoryLot.material).where(
            func.lower(func.trim(Material.name)) == material_name_key(material_name)
        )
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
