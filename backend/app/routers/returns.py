from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.dependencies import (
    DBSession,
    ReturnCreateUser,
    ReturnDeleteUser,
    ReturnEditUser,
    ViewUser,
)
from app.models.inventory import InventoryLot
from app.models.transaction import (
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReturnOrder,
)
from app.schemas.batch_return import BatchReturnCreate, BatchReturnResponse
from app.schemas.issue import IssueResponse, ReturnResponse, ReturnUpdate
from app.schemas.operations import DeletionResponse
from app.services.batch_returns import batch_return_issues
from app.services.deletions import delete_return
from app.services.edits import update_return
from app.services.issue_serializers import serialize_return
from app.services.material_groups import group_material_ids


router = APIRouter(prefix="/api/returns", tags=["退料记录"])


def return_load_options():
    details = selectinload(ReturnOrder.inventory_transactions).selectinload(
        InventoryTransaction.package_details
    )
    return (
        selectinload(ReturnOrder.material),
        selectinload(ReturnOrder.lot),
        selectinload(ReturnOrder.issue_order).selectinload(IssueOrder.material),
        details.selectinload(InventoryTransactionPackage.package),
    )


@router.get("", response_model=list[ReturnResponse])
def list_returns(
    _current_user: ViewUser,
    db: DBSession,
    pending_reentry: bool | None = None,
    material_id: int | None = None,
    lot_number: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[ReturnResponse]:
    statement = select(ReturnOrder).options(*return_load_options())
    if pending_reentry is not None:
        statement = statement.where(ReturnOrder.pending_reentry.is_(pending_reentry))
    if material_id is not None:
        statement = statement.where(
            ReturnOrder.material_id.in_(group_material_ids(db, material_id))
        )
    if lot_number and lot_number.strip():
        statement = statement.join(ReturnOrder.lot).where(
            InventoryLot.lot_number.contains(lot_number.strip())
        )
    returns = db.scalars(
        statement.order_by(ReturnOrder.id.desc()).offset(offset).limit(limit)
    ).all()
    return [serialize_return(returned) for returned in returns]


@router.post("/batch", response_model=BatchReturnResponse)
def post_batch_return(
    payload: BatchReturnCreate,
    operator: ReturnCreateUser,
    db: DBSession,
) -> BatchReturnResponse:
    try:
        result = batch_return_issues(db, payload, operator)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    return BatchReturnResponse(**result)


@router.patch("/{return_id}", response_model=IssueResponse)
def patch_return(
    return_id: int,
    payload: ReturnUpdate,
    operator: ReturnEditUser,
    db: DBSession,
) -> IssueResponse:
    return update_return(db, return_id, payload, operator)


@router.delete("/{return_id}", response_model=DeletionResponse)
def remove_return(
    return_id: int, _operator: ReturnDeleteUser, db: DBSession
) -> DeletionResponse:
    return delete_return(db, return_id)
