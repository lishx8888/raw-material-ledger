from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.dependencies import DBSession, InboundCreateUser, InboundDeleteUser, InboundEditUser, SampleCreateUser, SampleDeleteUser, SampleEditUser, ViewUser
from app.models.enums import InboundStatus
from app.models.inventory import InventoryLot
from app.models.transaction import InboundOrder
from app.schemas.inventory import (
    InboundCreate,
    InboundDetailResponse,
    InboundListResponse,
    InboundUpdate,
    LotDetailResponse,
    SampleCreate,
    SampleRecordListItem,
    SampleUpdate,
)
from app.schemas.batch_sampling import BatchSampleCreate, BatchSampleResponse
from app.schemas.operations import DeletionResponse
from app.services.batch_sampling import batch_sample_inbounds
from app.services.deletions import delete_inbound, delete_sample
from app.services.edits import update_inbound, update_sample
from app.services.inbounds import (
    create_inbound,
    get_inbound,
    inbound_load_options,
    list_pending_samples,
    list_sampled_records,
    sample_inbound,
)
from app.services.serializers import serialize_inbound


router = APIRouter(prefix="/api/inbounds", tags=["入库与取样"])


@router.get("", response_model=list[InboundListResponse])
def list_inbounds(
    _current_user: ViewUser,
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
    inbound_id: int, _operator: InboundDeleteUser, db: DBSession
) -> DeletionResponse:
    return delete_inbound(db, inbound_id)


@router.get("/samples", response_model=list[SampleRecordListItem])
def list_sampled(
    _current_user: ViewUser, db: DBSession
) -> list[SampleRecordListItem]:
    return list_sampled_records(db)


@router.get("/samples/pending-reentry", response_model=list[LotDetailResponse])
def list_pending_reentry_samples(
    _current_user: ViewUser, db: DBSession
) -> list[LotDetailResponse]:
    return list_pending_samples(db)


@router.post("/samples/batch", response_model=BatchSampleResponse)
def post_batch_sample(
    payload: BatchSampleCreate,
    operator: SampleCreateUser,
    db: DBSession,
) -> BatchSampleResponse:
    try:
        result = batch_sample_inbounds(db, payload, operator)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    return BatchSampleResponse(**result)


@router.delete("/samples/{sample_id}", response_model=DeletionResponse)
def remove_sample(
    sample_id: int, _operator: SampleDeleteUser, db: DBSession
) -> DeletionResponse:
    return delete_sample(db, sample_id)


@router.patch("/samples/{sample_id}", response_model=InboundDetailResponse)
def patch_sample(
    sample_id: int,
    payload: SampleUpdate,
    operator: SampleEditUser,
    db: DBSession,
) -> InboundDetailResponse:
    return update_sample(db, sample_id, payload, operator)


@router.patch("/{inbound_id}", response_model=InboundDetailResponse)
def patch_inbound(
    inbound_id: int,
    payload: InboundUpdate,
    operator: InboundEditUser,
    db: DBSession,
) -> InboundDetailResponse:
    return update_inbound(db, inbound_id, payload, operator)


@router.get("/{inbound_id}", response_model=InboundDetailResponse)
def get_inbound_detail(
    inbound_id: int, _current_user: ViewUser, db: DBSession
) -> InboundDetailResponse:
    return get_inbound(db, inbound_id, detail=True)


@router.post(
    "", response_model=InboundDetailResponse, status_code=status.HTTP_201_CREATED
)
def post_inbound(
    payload: InboundCreate, operator: InboundCreateUser, db: DBSession
) -> InboundDetailResponse:
    return create_inbound(db, payload, operator)


@router.post("/{inbound_id}/sample", response_model=InboundDetailResponse)
def post_sample(
    inbound_id: int,
    payload: SampleCreate,
    operator: SampleCreateUser,
    db: DBSession,
) -> InboundDetailResponse:
    return sample_inbound(db, inbound_id, payload, operator)
