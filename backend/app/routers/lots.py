from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from app.dependencies import DBSession, ExpireProcessUser, InboundDeleteUser, ViewUser
from app.models.enums import LotStatus
from app.models.inventory import InventoryLot, InventoryPackage
from app.models.transaction import (
    InventoryTransaction,
    InventoryTransactionPackage,
    ReturnOrder,
    SampleRecord,
)
from app.schemas.inventory import (
    LotDeleteResponse,
    LotDetailResponse,
    LotResponse,
)
from app.schemas.operations import LotExpireCreate
from app.services.expiry import expire_lot
from app.services.inbounds import get_lot, lot_load_options
from app.services.serializers import serialize_lot


router = APIRouter(prefix="/api/lots", tags=["库存批次"])


@router.get("", response_model=list[LotResponse])
def list_lots(
    _current_user: ViewUser,
    db: DBSession,
    status: LotStatus | None = None,
    material_id: int | None = None,
    lot_number: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[LotResponse]:
    statement = select(InventoryLot).options(*lot_load_options())
    if status is not None:
        statement = statement.where(InventoryLot.status == status)
    if material_id is not None:
        statement = statement.where(InventoryLot.material_id == material_id)
    if lot_number and lot_number.strip():
        statement = statement.where(
            InventoryLot.lot_number.contains(lot_number.strip())
        )
    lots = db.scalars(
        statement.order_by(InventoryLot.id.desc()).offset(offset).limit(limit)
    ).all()
    return [serialize_lot(lot) for lot in lots]


@router.delete("/{lot_id}", response_model=LotDeleteResponse)
def remove_orphan_lot(
    lot_id: int,
    _admin: InboundDeleteUser,
    db: DBSession,
) -> LotDeleteResponse:
    lot = db.get(InventoryLot, lot_id)
    if lot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="批次不存在")
    if lot.inbound_order_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该批次仍关联入库单，请在入库管理中删除对应入库单",
        )
    references = (
        ("取样记录", SampleRecord, SampleRecord.lot_id),
        ("库存流水", InventoryTransaction, InventoryTransaction.lot_id),
        ("流水包装明细", InventoryTransactionPackage, InventoryTransactionPackage.lot_id),
        ("退料单", ReturnOrder, ReturnOrder.lot_id),
    )
    for label, model, column in references:
        exists_row = db.scalar(select(model.id).where(column == lot.id).limit(1))
        if exists_row is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"该批次仍关联{label}，不能删除；待补录取样请先在取样管理删除取样记录",
            )
    try:
        db.execute(delete(InventoryPackage).where(InventoryPackage.lot_id == lot.id))
        db.delete(lot)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该批次仍关联业务记录，不能删除",
        ) from None
    return LotDeleteResponse(message="残留批次已删除")


@router.get("/{lot_id}", response_model=LotDetailResponse)
def get_lot_detail(
    lot_id: int, _current_user: ViewUser, db: DBSession
) -> LotDetailResponse:
    return get_lot(db, lot_id, detail=True)


@router.post("/{lot_id}/expire", response_model=LotDetailResponse)
def post_lot_expire(
    lot_id: int,
    payload: LotExpireCreate,
    operator: ExpireProcessUser,
    db: DBSession,
) -> LotDetailResponse:
    return expire_lot(db, lot_id, payload, operator)
