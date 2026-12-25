import hashlib
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import get_settings
from app.models.enums import (
    InboundStatus,
    LotStatus,
    MaterialCategory,
    MaterialType,
    PackageStatus,
    TransactionType,
)
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    InventoryTransactionPackage,
    SampleRecord,
)
from app.models.user import SystemConfig, User
from app.schemas.inventory import (
    InboundCreate,
    InboundDetailResponse,
    LotDetailResponse,
    SampleCreate,
    SampleRecordListItem,
)
from app.schemas.material import MaterialResponse
from app.services.operators import resolve_operator
from app.services.serializers import serialize_inbound, serialize_lot
from app.services.units import ensure_integer_quantity, is_packaging


DEFAULT_SAMPLE_WEIGHT = Decimal("0.060")
MAX_QUANTITY = Decimal("99999999999.999")
QUANTUM = Decimal("0.001")


def business_now() -> datetime:
    return datetime.now(get_settings().timezone)


def document_number(prefix: str) -> str:
    return f"{prefix}{business_now():%Y%m%d}{uuid4().hex}"


def inbound_load_options():
    return (
        selectinload(InboundOrder.lots).selectinload(InventoryLot.material),
        selectinload(InboundOrder.lots).selectinload(InventoryLot.packages),
        selectinload(InboundOrder.lots).selectinload(InventoryLot.sample_record),
    )


def lot_load_options():
    return (
        selectinload(InventoryLot.material),
        selectinload(InventoryLot.packages),
        selectinload(InventoryLot.sample_record),
        selectinload(InventoryLot.inbound_order),
    )


def get_inbound(
    db: Session, inbound_id: int, detail: bool = True
) -> InboundDetailResponse:
    order = db.scalar(
        select(InboundOrder)
        .where(InboundOrder.id == inbound_id)
        .options(*inbound_load_options())
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="入库单不存在")
    return serialize_inbound(order, detail=detail)


def get_lot(db: Session, lot_id: int, detail: bool = True) -> LotDetailResponse:
    lot = db.scalar(
        select(InventoryLot)
        .where(InventoryLot.id == lot_id)
        .options(*lot_load_options())
    )
    if lot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="批次不存在")
    return serialize_lot(lot, detail=detail)


def list_pending_samples(db: Session) -> list[LotDetailResponse]:
    """列出入库单已删除但取样记录仍保留为待补录的批次。"""
    lots = list(
        db.scalars(
            select(InventoryLot)
            .join(SampleRecord, SampleRecord.lot_id == InventoryLot.id)
            .where(
                InventoryLot.inbound_order_id.is_(None),
                SampleRecord.pending_reentry.is_(True),
            )
            .options(*lot_load_options())
            .order_by(InventoryLot.id.desc())
        ).all()
    )
    return [serialize_lot(lot, detail=True) for lot in lots]


def list_sampled_records(db: Session, limit: int = 200) -> list[SampleRecordListItem]:
    """按取样时间倒序列出已生效的取样记录。"""
    samples = list(
        db.scalars(
            select(SampleRecord)
            .options(
                joinedload(SampleRecord.package),
                joinedload(SampleRecord.lot).joinedload(InventoryLot.material),
                joinedload(SampleRecord.lot).joinedload(InventoryLot.inbound_order),
            )
            .where(SampleRecord.pending_reentry.is_(False))
            .order_by(SampleRecord.sampled_at.desc(), SampleRecord.id.desc())
            .limit(limit)
        ).all()
    )
    result: list[SampleRecordListItem] = []
    for sample in samples:
        lot = sample.lot
        if lot is None or lot.material is None:
            continue
        order = lot.inbound_order
        package = sample.package
        result.append(
            SampleRecordListItem(
                id=sample.id,
                request_id=sample.request_id,
                inbound_order_id=order.id if order is not None else None,
                inbound_order_no=order.order_no if order is not None else None,
                material=MaterialResponse.model_validate(lot.material),
                lot_id=lot.id,
                lot_number=lot.lot_number,
                package_id=sample.package_id,
                package_no=package.package_no if package is not None else None,
                sample_weight=sample.sample_weight,
                sampled_at=sample.sampled_at,
                operator_id=sample.operator_id,
                operator_name=sample.operator_name,
                operator_employee_id=sample.operator_employee_id,
                recorder_name=sample.recorder_name,
                remark=sample.remark,
                pending_reentry=sample.pending_reentry,
            )
        )
    return result


def _json_value(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"不支持的请求字段类型: {type(value)}")


def request_fingerprint(data: dict) -> str:
    canonical = json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=_json_value,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _inbound_fingerprint(payload: InboundCreate) -> str:
    return request_fingerprint(payload.model_dump(exclude={"request_id"}))


def _sample_fingerprint(inbound_id: int, payload: SampleCreate) -> str:
    data = payload.model_dump(exclude={"request_id"})
    data["inbound_id"] = inbound_id
    return request_fingerprint(data)


def _normalize_business_time(value: datetime | None) -> datetime:
    """把业务时间归一化到系统时区，不做“不得晚于当前时间”的限制。"""
    settings = get_settings()
    if value is None:
        return business_now()
    if value.tzinfo is None:
        return value.replace(tzinfo=settings.timezone)
    return value.astimezone(settings.timezone)


def _normalize_received_at(value: datetime | None) -> datetime:
    normalized = _normalize_business_time(value)
    if normalized > business_now():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="业务时间不能晚于当前时间",
        )
    return normalized


def _normalize_returned_at(
    value: datetime | None, issued_at: datetime | None
) -> datetime:
    """退料时间不得早于原领用时间，最晚可登记到原领用时间的次日。

    退料默认取领用时间次日，领用当天补录时该默认值落在未来，因此退料时间
    允许登记到领用时间次日；其余业务时间仍不允许未来时间。
    """
    normalized = _normalize_business_time(value)
    if issued_at is None:
        if normalized > business_now():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="业务时间不能晚于当前时间",
            )
        return normalized
    if normalized < issued_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="退料时间不能早于领用时间",
        )
    if normalized > max(business_now(), issued_at + timedelta(days=1)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="退料时间不能晚于原领用时间的次日",
        )
    return normalized


def _find_inbound_by_request(db: Session, request_id: str) -> InboundOrder | None:
    return db.scalar(
        select(InboundOrder)
        .where(InboundOrder.request_id == request_id)
        .options(*inbound_load_options())
    )


def _handle_inbound_integrity_error(
    db: Session,
    payload: InboundCreate,
    fingerprint: str,
) -> InboundDetailResponse:
    existing = _find_inbound_by_request(db, payload.request_id)
    if existing is not None:
        if existing.request_fingerprint == fingerprint:
            return serialize_inbound(existing, detail=True)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="request_id 已用于其他入库请求",
        )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="request_id 已用于其他库存流水或单据数据冲突",
    )


def create_inbound(
    db: Session, payload: InboundCreate, operator: User, *, commit: bool = True
) -> InboundDetailResponse:
    fingerprint = _inbound_fingerprint(payload)
    try:
        existing = _find_inbound_by_request(db, payload.request_id)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="request_id 已用于其他入库请求",
                )
            return serialize_inbound(existing, detail=True)

        from app.services.replay import lock_material

        material = lock_material(db, payload.material_id)
        if not material.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="停用原料不能入库"
            )
        # 同一原料/包材批号可能多次购买入库，每次入库通常形成独立批次；
        # 仅当存在原入库单已删除的孤立批次时，沿用该批次恢复下游待补录记录。
        existing_lot = db.scalar(
            select(InventoryLot)
            .where(
                InventoryLot.material_id == material.id,
                InventoryLot.lot_number == payload.lot_number,
                InventoryLot.inbound_order_id.is_(None),
            )
            .order_by(InventoryLot.id.desc())
            .limit(1)
            .options(
                selectinload(InventoryLot.packages),
                selectinload(InventoryLot.sample_record),
            )
        )

        restoring = existing_lot is not None
        # 包装类型不再由用户选择：统一按包装规格 × 包装数量登记，
        # 数量为 1 视为单独包装，大于 1 视为整包装。
        if payload.package_weight is not None and payload.package_count is not None:
            package_weight = payload.package_weight
            package_count = payload.package_count
        elif payload.actual_weight is not None:
            package_weight = payload.actual_weight
            package_count = 1
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="请填写包装规格（kg/包）和包装数量（包）",
            )
        ensure_integer_quantity(material, package_weight, "包装规格")
        packaging_mode = (
            MaterialType.BULK
            if package_count == 1
            else MaterialType.FULL_PACKAGE
        )
        total_weight = package_weight * package_count

        if total_weight > MAX_QUANTITY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="入库总重量超出允许范围"
            )
        received_at = _normalize_received_at(payload.received_at)
        operator_snapshot = resolve_operator(
            db,
            operator,
            payload.operator_employee_id,
            payload.operator_name,
            received_at.date(),
        )
        order_no = (
            existing_lot.pending_order_no
            if restoring and existing_lot.pending_order_no
            else document_number("INB")
        )
        order = InboundOrder(
            order_no=order_no,
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            status=InboundStatus.PENDING_SAMPLE,
            received_at=received_at,
            operator_id=operator_snapshot.operator_id,
            operator_name=operator_snapshot.operator_name,
            operator_employee_id=operator_snapshot.operator_employee_id,
            recorder_name=operator_snapshot.recorder_name,
            remark=payload.remark,
        )
        if restoring:
            lot = existing_lot
            lot.inbound_order = order
            lot.pending_order_no = None
            lot.package_weight = package_weight
            lot.packaging_mode = packaging_mode
            lot.status = LotStatus.PENDING_SAMPLE
            lot.supplier = payload.supplier
            lot.production_date = payload.production_date
            lot.expiry_date = payload.expiry_date
            lot.remark = payload.remark
            retained = sorted(lot.packages, key=lambda item: item.package_no)
            packages = []
            for index in range(1, package_count + 1):
                package = (
                    retained[index - 1]
                    if index <= len(retained)
                    else InventoryPackage(lot=lot, package_no=index)
                )
                package.initial_weight = package_weight
                package.current_weight = package_weight
                package.opened = False
                package.is_retired = False
                package.status = PackageStatus.PENDING_SAMPLE
                packages.append(package)
            for package in retained[package_count:]:
                package.current_weight = Decimal("0.000")
                package.opened = False
                package.is_retired = True
                package.status = PackageStatus.EMPTY
            if lot.sample_record is not None:
                lot.sample_record.pending_reentry = True
        else:
            lot = InventoryLot(
                material=material,
                inbound_order=order,
                lot_number=payload.lot_number,
                package_weight=package_weight,
                packaging_mode=packaging_mode,
                status=LotStatus.PENDING_SAMPLE,
                supplier=payload.supplier,
                production_date=payload.production_date,
                expiry_date=payload.expiry_date,
                remark=payload.remark,
            )
            packages = [
                InventoryPackage(
                    lot=lot,
                    package_no=index,
                    initial_weight=package_weight,
                    current_weight=package_weight,
                    opened=False,
                    status=PackageStatus.PENDING_SAMPLE,
                )
                for index in range(1, package_count + 1)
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
            occurred_at=received_at,
            operator_id=operator_snapshot.operator_id,
            operator_name=operator_snapshot.operator_name,
            operator_employee_id=operator_snapshot.operator_employee_id,
            recorder_name=operator_snapshot.recorder_name,
            inbound_order_id=order.id,
            remark=payload.remark,
            event_data=json.dumps(
                {
                    "initial": order.order_no.startswith("INI"),
                    "packaging_mode": packaging_mode.value,
                    "packages": [
                        {
                            "package_id": package.id,
                            "weight": format(package.initial_weight, ".3f"),
                            "opened": False,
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
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError:
        db.rollback()
        return _handle_inbound_integrity_error(db, payload, fingerprint)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_inbound(db, order.id, detail=True)


def _configured_sample_weight(db: Session) -> Decimal:
    configured = db.scalar(
        select(SystemConfig.value).where(SystemConfig.key == "sample_weight_kg")
    )
    if configured is None:
        return DEFAULT_SAMPLE_WEIGHT
    try:
        weight = Decimal(configured.strip())
        if not weight.is_finite() or weight <= 0 or weight > MAX_QUANTITY:
            raise InvalidOperation
        quantized = weight.quantize(QUANTUM)
        if quantized != weight:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="sample_weight_kg 配置无效",
        ) from None
    return quantized


def _handle_sample_integrity_error(
    db: Session,
    inbound_id: int,
    payload: SampleCreate,
    fingerprint: str,
) -> InboundDetailResponse:
    existing = db.scalar(
        select(SampleRecord).where(SampleRecord.request_id == payload.request_id)
    )
    if existing is not None and existing.request_fingerprint == fingerprint:
        return get_inbound(db, inbound_id, detail=True)
    sampled_lot = db.scalar(
        select(SampleRecord.id)
        .join(InventoryLot, SampleRecord.lot_id == InventoryLot.id)
        .where(InventoryLot.inbound_order_id == inbound_id)
    )
    if sampled_lot is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="该批次已取样，不能重复取样"
        )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="request_id 已用于其他库存流水或取样数据冲突",
    )


def sample_inbound(
    db: Session,
    inbound_id: int,
    payload: SampleCreate,
    operator: User,
    *,
    commit: bool = True,
) -> InboundDetailResponse:
    fingerprint = _sample_fingerprint(inbound_id, payload)
    try:
        existing = db.scalar(
            select(SampleRecord).where(SampleRecord.request_id == payload.request_id)
        )
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="request_id 已用于其他取样请求",
                )
            return get_inbound(db, inbound_id, detail=True)

        lot = db.scalar(
            select(InventoryLot)
            .where(InventoryLot.inbound_order_id == inbound_id)
            .with_for_update()
        )
        if lot is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="入库单不存在")
        from app.services.replay import lock_material

        material = lock_material(db, lot.material_id)
        packages = list(
            db.scalars(
                select(InventoryPackage)
                .where(InventoryPackage.lot_id == lot.id)
                .order_by(InventoryPackage.package_no)
                .with_for_update()
            ).all()
        )
        existing_sample = db.scalar(
            select(SampleRecord)
            .where(SampleRecord.lot_id == lot.id)
            .with_for_update()
        )
        if existing_sample is not None:
            if (
                existing_sample.request_id == payload.request_id
                and existing_sample.request_fingerprint == fingerprint
            ):
                return get_inbound(db, inbound_id, detail=True)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="该批次已取样，不能重复取样",
            )
        if lot.status != LotStatus.PENDING_SAMPLE:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="批次当前状态不允许取样"
            )
        package = next(
            (item for item in packages if item.id == payload.package_id), None
        )
        if package is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="取样包装不属于该入库批次",
            )
        sampled_at = _normalize_received_at(payload.sampled_at)
        order = db.get(InboundOrder, inbound_id)
        if sampled_at < order.received_at:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="取样时间不能早于入库时间",
            )
        if lot.expiry_date is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="批次缺少有效期"
            )
        if sampled_at.date() > lot.expiry_date:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="批次已过期，不能取样"
            )
        is_packaging = material.material_category == MaterialCategory.PACKAGING
        if payload.sample_weight is not None:
            sample_weight = payload.sample_weight.quantize(QUANTUM)
        elif is_packaging:
            sample_weight = Decimal("1.000")
        else:
            sample_weight = _configured_sample_weight(db)
        if is_packaging:
            ensure_integer_quantity(material, sample_weight, "取样数量")
        if not is_packaging and package.current_weight <= sample_weight:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="指定包装余量不足，无法取样",
            )

        if not is_packaging:
            package.current_weight = (
                package.current_weight - sample_weight
            ).quantize(QUANTUM)
            package.opened = True
        for item in packages:
            item.status = PackageStatus.AVAILABLE
        lot.status = LotStatus.ACTIVE
        order.status = InboundStatus.COMPLETED
        operator_snapshot = resolve_operator(
            db,
            operator,
            payload.operator_employee_id,
            payload.operator_name,
            sampled_at.date(),
        )
        sample = SampleRecord(
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            lot=lot,
            package=package,
            sample_weight=sample_weight,
            sampled_at=sampled_at,
            operator_id=operator_snapshot.operator_id,
            operator_name=operator_snapshot.operator_name,
            operator_employee_id=operator_snapshot.operator_employee_id,
            recorder_name=operator_snapshot.recorder_name,
            remark=payload.remark,
        )
        db.add(sample)
        db.flush()
        if not is_packaging:
            transaction = InventoryTransaction(
                transaction_no=document_number("TXN"),
                request_id=payload.request_id,
                request_fingerprint=fingerprint,
                material_id=lot.material_id,
                transaction_type=TransactionType.SAMPLE,
                action_code=TransactionType.SAMPLE.value,
                lot_id=lot.id,
                quantity=sample_weight,
                occurred_at=sampled_at,
                operator_id=operator_snapshot.operator_id,
                operator_name=operator_snapshot.operator_name,
                operator_employee_id=operator_snapshot.operator_employee_id,
                recorder_name=operator_snapshot.recorder_name,
                sample_record_id=sample.id,
                remark=payload.remark,
            )
            db.add(transaction)
            db.flush()
            transaction.root_transaction_id = transaction.id
            transaction.package_details = [
                InventoryTransactionPackage(
                    package_id=package.id,
                    lot_id=lot.id,
                    sequence_no=1,
                    weight=sample_weight,
                )
            ]
        from app.services.replay import replay_material

        replay_material(db, material.id, payload.request_id)
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError:
        db.rollback()
        return _handle_sample_integrity_error(db, inbound_id, payload, fingerprint)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_inbound(db, inbound_id, detail=True)
