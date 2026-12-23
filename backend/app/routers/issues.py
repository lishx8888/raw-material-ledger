from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select

from app.dependencies import (
    DBSession,
    IssueCreateUser,
    IssueDeleteUser,
    IssueEditUser,
    IssuePickingUser,
    ReturnCreateUser,
    ViewUser,
)
from app.models.enums import IssueStatus
from app.models.transaction import IssueOrder
from app.schemas.issue import (
    IssueCreate,
    IssuePreviewCreate,
    IssuePreviewResponse,
    IssueResponse,
    IssueUpdate,
    ReturnCreate,
)
from app.schemas.operations import DeletionResponse
from app.schemas.picking import PickingListRequest, PickingListResponse
from app.services.deletions import delete_issue
from app.services.operators import business_today
from app.services.picking_list import build_picking_workbook, get_picking_list
from app.services.edits import update_issue
from app.services.issue_serializers import serialize_issue
from app.services.issues import (
    create_issue,
    get_issue,
    issue_load_options,
    preview_issue,
    return_issue,
)
from app.services.material_groups import group_material_ids


router = APIRouter(prefix="/api/issues", tags=["领用与退料"])


@router.post("/preview", response_model=IssuePreviewResponse)
def post_issue_preview(
    payload: IssuePreviewCreate, _current_user: ViewUser, db: DBSession
) -> IssuePreviewResponse:
    return preview_issue(db, payload)


@router.post("/picking-list", response_model=PickingListResponse)
def post_issue_picking_list(
    payload: PickingListRequest,
    _current_user: IssuePickingUser,
    db: DBSession,
) -> PickingListResponse:
    try:
        return get_picking_list(db, payload.order_ids)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None


@router.post("/picking-list/export")
def post_issue_picking_list_export(
    payload: PickingListRequest,
    _current_user: IssuePickingUser,
    db: DBSession,
) -> Response:
    try:
        picking = get_picking_list(db, payload.order_ids)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    content = build_picking_workbook(picking.rows)
    filename = f"领料单明细_{business_today():%Y%m%d}.xlsx"
    return Response(
        content=content,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                'attachment; filename="picking_list.xlsx"; '
                f"filename*=UTF-8''{quote(filename)}"
            )
        },
    )


@router.get("", response_model=list[IssueResponse])
def list_issues(
    _current_user: ViewUser,
    db: DBSession,
    status_filter: Annotated[IssueStatus | None, Query(alias="status")] = None,
    material_id: int | None = None,
    order_no: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[IssueResponse]:
    statement = select(IssueOrder).options(*issue_load_options())
    if status_filter is not None:
        statement = statement.where(IssueOrder.status == status_filter)
    if material_id is not None:
        statement = statement.where(
            IssueOrder.material_id.in_(group_material_ids(db, material_id))
        )
    if order_no and order_no.strip():
        statement = statement.where(IssueOrder.order_no.contains(order_no.strip()))
    orders = db.scalars(
        statement.order_by(IssueOrder.id.desc()).offset(offset).limit(limit)
    ).all()
    return [serialize_issue(order) for order in orders]


@router.delete("/{issue_id}", response_model=DeletionResponse)
def remove_issue(issue_id: int, _operator: IssueDeleteUser, db: DBSession) -> DeletionResponse:
    return delete_issue(db, issue_id)


@router.patch("/{issue_id}", response_model=IssueResponse)
def patch_issue(
    issue_id: int,
    payload: IssueUpdate,
    operator: IssueEditUser,
    db: DBSession,
) -> IssueResponse:
    return update_issue(db, issue_id, payload, operator)


@router.get("/{issue_id}", response_model=IssueResponse)
def get_issue_detail(
    issue_id: int, _current_user: ViewUser, db: DBSession
) -> IssueResponse:
    return get_issue(db, issue_id)


@router.post("", response_model=IssueResponse, status_code=status.HTTP_201_CREATED)
def post_issue(
    payload: IssueCreate, operator: IssueCreateUser, db: DBSession
) -> IssueResponse:
    return create_issue(db, payload, operator)


@router.post("/{issue_id}/return", response_model=IssueResponse)
def post_issue_return(
    issue_id: int,
    payload: ReturnCreate,
    operator: ReturnCreateUser,
    db: DBSession,
) -> IssueResponse:
    return return_issue(db, issue_id, payload, operator)
