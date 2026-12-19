from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import select

from app.dependencies import AdminUser, CurrentUser, DBSession, SamplerUser, WarehouseUser
from app.models.enums import InboundStatus
from app.models.inventory import InventoryLot
from app.models.transaction import InboundOrder
from app.schemas.inventory import (
    InboundCreate,
    InboundDetailResponse,
    InboundListResponse,
    SampleCreate,
)
from app.schemas.operations import DeletionResponse
from app.services.deletions import delete_inbound, delete_sample
from app.services.inbounds import (
    create_inbound,
    get_inbound,
    inbound_load_options,
    sample_inbound,
)
from app.services.serializers import serialize_inbound


router = APIRouter(prefix="/api/inbounds", tags=["入库与取样"])


@router.get("", response_model=list[InboundListResponse])
def list_inbounds(
    _current_user: CurrentUser,
    db: DBSession,
    status_filter: Annotated[InboundStatus | None, Query(alias="status")] = None,
    material_id: int | None = None,
    lot_number: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[InboundListResponse]:
    statement = select(InboundOrder).options(*inbound_load_options())
    if status_filter is not None:
        statement = statement.where(InboundOrder.status == status_filter)
    if material_id is not None or (lot_number and lot_number.strip()):
        statement = statement.join(InboundOrder.lots)
        if material_id is not None:
            statement = statement.where(InventoryLot.material_id == material_id)
        if lot_number and lot_number.strip():
            statement = statement.where(
                InventoryLot.lot_number.contains(lot_number.strip())
            )
    orders = db.scalars(
        statement.order_by(InboundOrder.id.desc()).offset(offset).limit(limit)
    ).all()
    return [serialize_inbound(order) for order in orders]


@router.delete("/{inbound_id}", response_model=DeletionResponse)
def remove_inbound(
    inbound_id: int, _operator: AdminUser, db: DBSession
) -> DeletionResponse:
    return delete_inbound(db, inbound_id)


@router.delete("/samples/{sample_id}", response_model=DeletionResponse)
def remove_sample(
    sample_id: int, _operator: AdminUser, db: DBSession
) -> DeletionResponse:
    return delete_sample(db, sample_id)


@router.get("/{inbound_id}", response_model=InboundDetailResponse)
def get_inbound_detail(
    inbound_id: int, _current_user: CurrentUser, db: DBSession
) -> InboundDetailResponse:
    return get_inbound(db, inbound_id, detail=True)


@router.post(
    "", response_model=InboundDetailResponse, status_code=status.HTTP_201_CREATED
)
def post_inbound(
    payload: InboundCreate, operator: WarehouseUser, db: DBSession
) -> InboundDetailResponse:
    return create_inbound(db, payload, operator)


@router.post("/{inbound_id}/sample", response_model=InboundDetailResponse)
def post_sample(
    inbound_id: int,
    payload: SampleCreate,
    operator: SamplerUser,
    db: DBSession,
) -> InboundDetailResponse:
    return sample_inbound(db, inbound_id, payload, operator)
