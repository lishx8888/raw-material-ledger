from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.dependencies import CurrentUser, DBSession, WarehouseUser
from app.models.enums import LotStatus
from app.models.inventory import InventoryLot
from app.schemas.inventory import LotDetailResponse, LotResponse
from app.schemas.operations import LotExpireCreate
from app.services.expiry import expire_lot
from app.services.inbounds import get_lot, lot_load_options
from app.services.serializers import serialize_lot


router = APIRouter(prefix="/api/lots", tags=["库存批次"])


@router.get("", response_model=list[LotResponse])
def list_lots(
    _current_user: CurrentUser,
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


@router.get("/{lot_id}", response_model=LotDetailResponse)
def get_lot_detail(
    lot_id: int, _current_user: CurrentUser, db: DBSession
) -> LotDetailResponse:
    return get_lot(db, lot_id, detail=True)


@router.post("/{lot_id}/expire", response_model=LotDetailResponse)
def post_lot_expire(
    lot_id: int,
    payload: LotExpireCreate,
    operator: WarehouseUser,
    db: DBSession,
) -> LotDetailResponse:
    return expire_lot(db, lot_id, payload, operator)
