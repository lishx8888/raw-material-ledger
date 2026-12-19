from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.dependencies import AdminUser, CurrentUser, DBSession, WarehouseUser
from app.models.inventory import InventoryLot
from app.models.transaction import (
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReturnOrder,
)
from app.schemas.issue import IssueResponse, ReturnResponse, ReturnUpdate
from app.schemas.operations import DeletionResponse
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
    _current_user: CurrentUser,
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


@router.patch("/{return_id}", response_model=IssueResponse)
def patch_return(
    return_id: int,
    payload: ReturnUpdate,
    operator: WarehouseUser,
    db: DBSession,
) -> IssueResponse:
    return update_return(db, return_id, payload, operator)


@router.delete("/{return_id}", response_model=DeletionResponse)
def remove_return(
    return_id: int, _operator: AdminUser, db: DBSession
) -> DeletionResponse:
    return delete_return(db, return_id)
