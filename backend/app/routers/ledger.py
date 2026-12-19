from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.dependencies import CurrentUser, DBSession
from app.models.enums import TransactionType
from app.schemas.ledger import LedgerEntryResponse
from app.services.ledger import (
    LedgerFilters,
    export_ledger,
    ledger_csv,
    list_ledger,
    list_transaction_versions,
)
from app.services.inbounds import business_now


router = APIRouter(prefix="/api/ledger", tags=["库存台账"])


def ledger_filters(
    date_from: date | None = None,
    date_to: date | None = None,
    material_id: int | None = None,
    lot_number: str | None = None,
    action_type: TransactionType | None = None,
    operator_id: int | None = None,
    operator_name: str | None = None,
    order_no: str | None = None,
) -> LedgerFilters:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="开始日期不能晚于结束日期"
        )
    return LedgerFilters(
        date_from=date_from,
        date_to=date_to,
        material_id=material_id,
        lot_number=lot_number,
        action_type=action_type,
        operator_id=operator_id,
        operator_name=operator_name,
        order_no=order_no,
    )


Filters = Annotated[LedgerFilters, Depends(ledger_filters)]


@router.get("", response_model=list[LedgerEntryResponse])
def get_ledger(
    _current_user: CurrentUser,
    db: DBSession,
    filters: Filters,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> list[LedgerEntryResponse]:
    return list_ledger(db, filters, offset, limit)


@router.get(
    "/transactions/{request_id}/versions",
    response_model=list[LedgerEntryResponse],
)
def get_transaction_versions(
    request_id: str, _current_user: CurrentUser, db: DBSession
) -> list[LedgerEntryResponse]:
    return list_transaction_versions(db, request_id)


@router.get("/export")
def export_ledger_csv(
    _current_user: CurrentUser, db: DBSession, filters: Filters
) -> Response:
    entries, truncated = export_ledger(db, filters)
    return Response(
        content=ledger_csv(entries),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f"attachment; filename=ledger_{business_now():%Y%m%d}.csv"
            ),
            "X-Export-Row-Count": str(len(entries)),
            "X-Export-Truncated": str(truncated).lower(),
        },
    )
