import json

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import (
    InboundStatus,
    LotStatus,
    MaterialType,
    PackageStatus,
    TransactionType,
)
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    InventoryTransactionPackage,
)
from app.models.user import User
from app.schemas.initial_stock import InitialStockCreate
from app.schemas.inventory import InboundDetailResponse
from app.services.inbounds import (
    MAX_QUANTITY,
    _normalize_received_at,
    document_number,
    get_inbound,
    inbound_load_options,
    request_fingerprint,
)
from app.services.issue_selection import ZERO, quantize
from app.services.operators import resolve_operator
from app.services.units import ensure_integer_quantity
from app.services.serializers import serialize_inbound


def _initial_fingerprint(payload: InitialStockCreate) -> str:
    return request_fingerprint(payload.model_dump(exclude={"request_id"}))


def _find_initial_by_request(
    db: Session, request_id: str
) -> InboundOrder | None:
    return db.scalar(
        select(InboundOrder)
        .where(InboundOrder.request_id == request_id)
        .options(*inbound_load_options())
    )


def _handle_initial_integrity_error(
    db: Session, payload: InitialStockCreate, fingerprint: str
) -> InboundDetailResponse:
    existing = _find_initial_by_request(db, payload.request_id)
    if existing is not None and existing.request_fingerprint == fingerprint:
        return serialize_inbound(existing, detail=True)
    duplicate_lot = db.scalar(
        select(InventoryLot.id).where(
            InventoryLot.material_id == payload.material_id,
            InventoryLot.lot_number == payload.lot_number,
        )
    )
    if duplicate_lot is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="该原料批号已存在"
        )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="request_id 已用于其他期初初始化或库存流水",
    )


def create_initial_stock(
    db: Session, payload: InitialStockCreate, operator: User
) -> InboundDetailResponse:
    fingerprint = _initial_fingerprint(payload)
    try:
        existing = _find_initial_by_request(db, payload.request_id)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="request_id 已用于其他期初初始化请求",
                )
            return serialize_inbound(existing, detail=True)
        from app.services.replay import lock_material

        material = lock_material(db, payload.material_id)
        if not material.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="停用原料不能初始化库存"
            )
        duplicate_lot = db.scalar(
            select(InventoryLot.id).where(
                InventoryLot.material_id == material.id,
                InventoryLot.lot_number == payload.lot_number,
            )
        )
        if duplicate_lot is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="该原料批号已存在"
            )
        ensure_integer_quantity(material, payload.package_weight, "包装规格")
        for package in payload.packages:
            ensure_integer_quantity(material, package.weight, "期初余量")
        total_weight = quantize(
            sum((package.weight for package in payload.packages), ZERO)
        )
        if total_weight > MAX_QUANTITY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="期初总重量超出允许范围"
            )

        initialized_at = _normalize_received_at(payload.received_at)
        operator_snapshot = resolve_operator(
            db,
            operator,
            payload.operator_employee_id,
            payload.operator_name,
            initialized_at.date(),
        )
        expired = initialized_at.date() > payload.expiry_date
        remark = "期初初始化" + (f"；{payload.remark}" if payload.remark else "")
        order = InboundOrder(
            order_no=document_number("INI"),
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            status=InboundStatus.COMPLETED,
            received_at=initialized_at,
            operator_id=operator_snapshot.operator_id,
            operator_name=operator_snapshot.operator_name,
            operator_employee_id=operator_snapshot.operator_employee_id,
            recorder_name=operator_snapshot.recorder_name,
            remark=remark,
        )
        packaging_mode = (
            MaterialType.BULK
            if len(payload.packages) == 1
            else MaterialType.FULL_PACKAGE
        )
        lot = InventoryLot(
            material=material,
            inbound_order=order,
            lot_number=payload.lot_number,
            package_weight=payload.package_weight,
            packaging_mode=packaging_mode,
            status=LotStatus.CLOSED if expired else LotStatus.ACTIVE,
            production_date=payload.production_date,
            expiry_date=payload.expiry_date,
            supplier=payload.supplier,
            remark=remark,
        )
        package_status = PackageStatus.EXPIRED if expired else PackageStatus.AVAILABLE
        packages = [
            InventoryPackage(
                lot=lot,
                package_no=index,
                initial_weight=quantize(package.weight),
                current_weight=quantize(package.weight),
                opened=package.opened,
                status=package_status,
            )
            for index, package in enumerate(payload.packages, start=1)
        ]
        db.add(order)
        db.flush()
        transaction = InventoryTransaction(
            transaction_no=document_number("TXN"),
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            material_id=material.id,
            transaction_type=TransactionType.INBOUND,
            action_code=TransactionType.INBOUND.value,
            lot_id=lot.id,
            quantity=total_weight,
            occurred_at=initialized_at,
            operator_id=operator_snapshot.operator_id,
            operator_name=operator_snapshot.operator_name,
            operator_employee_id=operator_snapshot.operator_employee_id,
            recorder_name=operator_snapshot.recorder_name,
            inbound_order_id=order.id,
            remark=remark,
            event_data=json.dumps(
                {
                    "initial": True,
                    "packaging_mode": packaging_mode.value,
                    "packages": [
                        {
                            "package_id": package.id,
                            "weight": format(package.initial_weight, ".3f"),
                            "opened": package.opened,
                        }
                        for package in packages
                    ],
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
        )
        db.add(transaction)
        db.flush()
        transaction.root_transaction_id = transaction.id
        transaction.package_details = [
            InventoryTransactionPackage(
                package_id=package.id,
                lot_id=lot.id,
                sequence_no=index,
                weight=package.initial_weight,
            )
            for index, package in enumerate(packages, start=1)
        ]
        from app.services.replay import replay_material

        replay_material(db, material.id, payload.request_id)
        db.commit()
    except IntegrityError:
        db.rollback()
        return _handle_initial_integrity_error(db, payload, fingerprint)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_inbound(db, order.id, detail=True)
