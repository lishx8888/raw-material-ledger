from decimal import Decimal

from app.models.inventory import InventoryLot
from app.models.transaction import InboundOrder
from app.schemas.inventory import (
    InboundDetailResponse,
    InboundListResponse,
    LotDetailResponse,
    LotResponse,
    PackageResponse,
    SampleResponse,
)
from app.schemas.material import MaterialResponse


ZERO = Decimal("0.000")


def ordered_packages(lot: InventoryLot):
    return sorted(
        (package for package in lot.packages if not package.is_retired),
        key=lambda package: package.package_no,
    )


def lot_weights(lot: InventoryLot) -> tuple[Decimal, Decimal]:
    packages = ordered_packages(lot)
    return (
        sum((package.initial_weight for package in packages), ZERO),
        sum((package.current_weight for package in packages), ZERO),
    )


def serialize_lot(lot: InventoryLot, detail: bool = False) -> LotResponse:
    total_weight, current_weight = lot_weights(lot)
    data = {
        "id": lot.id,
        "inbound_order_id": lot.inbound_order_id,
        "pending_order_no": lot.pending_order_no,
        "pending_reentry": lot.inbound_order_id is None,
        "lot_number": lot.lot_number,
        "package_weight": lot.package_weight,
        "packaging_mode": lot.packaging_mode,
        "status": lot.status,
        "supplier": lot.supplier,
        "production_date": lot.production_date,
        "expiry_date": lot.expiry_date,
        "remark": lot.remark,
        "total_weight": total_weight,
        "current_weight": current_weight,
        "package_count": len(ordered_packages(lot)),
        "material": MaterialResponse.model_validate(lot.material),
    }
    if not detail:
        return LotResponse(**data)
    return LotDetailResponse(
        **data,
        inbound_order_no=lot.inbound_order.order_no if lot.inbound_order else None,
        packages=[
            PackageResponse.model_validate(package)
            for package in ordered_packages(lot)
        ],
        sample=(
            SampleResponse.model_validate(lot.sample_record)
            if lot.sample_record is not None
            else None
        ),
    )


def serialize_inbound(
    order: InboundOrder, detail: bool = False
) -> InboundListResponse:
    if len(order.lots) != 1:
        raise ValueError("入库单必须且只能包含一个批次")
    lot = order.lots[0]
    total_weight, current_weight = lot_weights(lot)
    data = {
        "id": order.id,
        "order_no": order.order_no,
        "request_id": order.request_id,
        "status": order.status,
        "received_at": order.received_at,
        "remark": order.remark,
        "operator_id": order.operator_id,
        "operator_name": order.operator_name,
        "operator_employee_id": order.operator_employee_id,
        "recorder_name": order.recorder_name,
        "created_at": order.created_at,
        "material": MaterialResponse.model_validate(lot.material),
        "lot_id": lot.id,
        "lot_number": lot.lot_number,
        "lot_status": lot.status,
        "package_weight": lot.package_weight,
        "packaging_mode": lot.packaging_mode,
        "supplier": lot.supplier,
        "production_date": lot.production_date,
        "expiry_date": lot.expiry_date,
        "total_weight": total_weight,
        "current_weight": current_weight,
        "package_count": len(ordered_packages(lot)),
    }
    if not detail:
        return InboundListResponse(**data)
    return InboundDetailResponse(
        **data,
        packages=[
            PackageResponse.model_validate(package)
            for package in ordered_packages(lot)
        ],
        sample=(
            SampleResponse.model_validate(lot.sample_record)
            if lot.sample_record is not None
            else None
        ),
    )
