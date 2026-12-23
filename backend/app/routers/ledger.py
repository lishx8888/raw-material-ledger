from datetime import date
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.dependencies import DBSession, LedgerExportUser, ViewUser
from app.models.enums import MaterialScope, TransactionType
from app.schemas.ledger import LatestLedgerMaterialResponse, LedgerEntryResponse
from app.services.ledger import (
    LedgerFilters,
    export_ledger,
    latest_ledger_material,
    ledger_csv,
    ledger_csv_row_count,
    ledger_export_filename,
    list_ledger,
    list_transaction_versions,
)
from app.services.inbounds import business_now


router = APIRouter(prefix="/api/ledger", tags=["库存台账"])


def ledger_filters(
    date_from: date | None = None,
    date_to: date | None = None,
    material_id: int | None = None,
    material_scope: MaterialScope | None = None,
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
        material_scope=material_scope,
        lot_number=lot_number,
        action_type=action_type,
        operator_id=operator_id,
        operator_name=operator_name,
        order_no=order_no,
    )


Filters = Annotated[LedgerFilters, Depends(ledger_filters)]


@router.get("", response_model=list[LedgerEntryResponse])
def get_ledger(
    _current_user: ViewUser,
    db: DBSession,
    filters: Filters,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[LedgerEntryResponse]:
    return list_ledger(db, filters, offset, limit)


@router.get("/latest-material", response_model=LatestLedgerMaterialResponse | None)
def get_latest_ledger_material(
    _current_user: ViewUser,
    db: DBSession,
    material_scope: MaterialScope | None = None,
) -> LatestLedgerMaterialResponse | None:
    return latest_ledger_material(db, material_scope)


@router.get(
    "/transactions/{request_id}/versions",
    response_model=list[LedgerEntryResponse],
)
def get_transaction_versions(
    request_id: str, _current_user: ViewUser, db: DBSession
) -> list[LedgerEntryResponse]:
    return list_transaction_versions(db, request_id)


@router.get("/export")
def export_ledger_csv(
    _current_user: LedgerExportUser, db: DBSession, filters: Filters
) -> Response:
    entries, truncated = export_ledger(db, filters)
    export_filename = ledger_export_filename(db, filters)
    ascii_filename = f"ledger_{business_now():%Y%m%d}.csv"
    return Response(
        content=ledger_csv(entries, include_material=filters.material_id is None),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_filename}"; '
                f"filename*=UTF-8''{quote(export_filename)}"
            ),
            "X-Export-Row-Count": str(ledger_csv_row_count(entries)),
            "X-Export-Truncated": str(truncated).lower(),
        },
    )
