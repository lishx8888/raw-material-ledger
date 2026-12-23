from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.enums import (
    InboundStatus,
    IssueStatus,
    LotStatus,
    PackageStatus,
    TransactionType,
)
from app.models.inventory import InventoryLot, InventoryPackage
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    IssueOrder,
)
from app.models.user import User
from app.schemas.inventory import LotDetailResponse
from app.schemas.operations import DashboardResponse, ExpiryLotResponse, LotExpireCreate
from app.services.configs import get_config_value
from app.services.inbounds import (
    business_now,
    get_lot,
    request_fingerprint,
)
from app.services.issue_selection import ZERO, quantize
from app.services.operators import resolve_operator
from app.services.stocks import list_stock_summary, package_stock_weights, serialize_stock_lot


def list_expiry(db: Session) -> list[ExpiryLotResponse]:
    today = business_now().date()
    warning_days = int(get_config_value(db, "expiry_warning_days"))
    warning_date = today + timedelta(days=warning_days)
    lots = db.scalars(
        select(InventoryLot)
        .where(
            InventoryLot.expiry_date.is_not(None),
            InventoryLot.expiry_date <= warning_date,
            InventoryLot.packages.any(InventoryPackage.current_weight > ZERO),
        )
        .options(
            selectinload(InventoryLot.material),
            selectinload(InventoryLot.packages),
            selectinload(InventoryLot.inbound_order),
        )
        .order_by(InventoryLot.expiry_date, InventoryLot.id)
    ).all()
    result = []
    for lot in lots:
        days_to_expiry = (lot.expiry_date - today).days
        is_expired = days_to_expiry < 0
        weights = package_stock_weights(list(lot.packages))
        pending_processing = is_expired and quantize(
            weights[PackageStatus.AVAILABLE]
            + weights[PackageStatus.PENDING_SAMPLE]
        ) > ZERO
        result.append(
            ExpiryLotResponse(
                lot=serialize_stock_lot(lot),
                days_to_expiry=days_to_expiry,
                expiry_status=(
                    "EXPIRED_PENDING"
                    if pending_processing
                    else "EXPIRED_PROCESSED" if is_expired else "EXPIRING"
                ),
                pending_processing=pending_processing,
            )
        )
    return result


def _expire_fingerprint(lot_id: int, payload: LotExpireCreate) -> str:
    data = payload.model_dump(exclude={"request_id"})
    data["lot_id"] = lot_id
    return request_fingerprint(data)


def _existing_expire_transaction(
    db: Session, request_id: str
) -> InventoryTransaction | None:
    return db.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.request_id == request_id,
            InventoryTransaction.version_no == 1,
        )
    )


def expire_lot(
    db: Session, lot_id: int, payload: LotExpireCreate, operator: User
) -> LotDetailResponse:
    fingerprint = _expire_fingerprint(lot_id, payload)
    try:
        existing = _existing_expire_transaction(db, payload.request_id)
        if existing is not None:
            if (
                existing.transaction_type == TransactionType.EXPIRED
                and existing.lot_id == lot_id
                and existing.request_fingerprint == fingerprint
            ):
                return get_lot(db, lot_id, detail=True)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="request_id 已用于其他过期处理或库存流水",
            )

        lot = db.scalar(
            select(InventoryLot).where(InventoryLot.id == lot_id).with_for_update()
        )
        if lot is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="批次不存在")
        from app.services.inbounds import _normalize_received_at
        from app.services.replay import PendingExpiry, lock_material, replay_material

        lock_material(db, lot.material_id)
        expired_at = _normalize_received_at(payload.expired_at)
        operator_snapshot = resolve_operator(
            db,
            operator,
            payload.operator_employee_id,
            payload.operator_name,
            expired_at.date(),
        )
        if lot.expiry_date is None or expired_at.date() <= lot.expiry_date:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="批次尚未过期，不能执行过期处理"
            )
        replay_material(
            db,
            lot.material_id,
            payload.request_id,
            pending_expiry=PendingExpiry(
                lot_id=lot_id,
                request_id=payload.request_id,
                fingerprint=fingerprint,
                expired_at=expired_at,
                operator=operator,
                operator_name=operator_snapshot.operator_name,
                operator_employee_id=operator_snapshot.operator_employee_id,
                remark=payload.remark,
            ),
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _existing_expire_transaction(db, payload.request_id)
        if (
            existing is not None
            and existing.transaction_type == TransactionType.EXPIRED
            and existing.lot_id == lot_id
            and existing.request_fingerprint == fingerprint
        ):
            return get_lot(db, lot_id, detail=True)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="过期处理请求冲突"
        ) from None
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_lot(db, lot_id, detail=True)


def get_dashboard(db: Session) -> DashboardResponse:
    pending_inbound_count = db.scalar(
        select(func.count(InboundOrder.id))
        .join(InventoryLot, InventoryLot.inbound_order_id == InboundOrder.id)
        .where(
            InboundOrder.status == InboundStatus.PENDING_SAMPLE,
            InventoryLot.status == LotStatus.PENDING_SAMPLE,
        )
    )
    pending_return_count = db.scalar(
        select(func.count(IssueOrder.id)).where(
            IssueOrder.status != IssueStatus.CLOSED,
            IssueOrder.expected_return_weight > IssueOrder.returned_weight,
        )
    )
    expiring_lot_count = sum(
        item.expiry_status == "EXPIRING" for item in list_expiry(db)
    )
    summary = list_stock_summary(db)
    return DashboardResponse(
        pending_inbound_count=pending_inbound_count or 0,
        pending_return_count=pending_return_count or 0,
        expiring_lot_count=expiring_lot_count,
        expired_weight=quantize(sum((item.expired_weight for item in summary), ZERO)),
        available_weight=quantize(sum((item.available_weight for item in summary), ZERO)),
    )
