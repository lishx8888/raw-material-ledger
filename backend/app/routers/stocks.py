from typing import Literal

from fastapi import APIRouter

from app.dependencies import DBSession, ViewUser
from app.models.enums import LotStatus, PackageStatus
from app.schemas.stock import (
    IssuablePackageResponse,
    StockLotResponse,
    StockPackageResponse,
    StockSummaryResponse,
)
from app.services.stocks import (
    list_issuable_packages,
    list_stock_lots,
    list_stock_packages,
    list_stock_summary,
)


router = APIRouter(prefix="/api/stocks", tags=["库存查询"])


@router.get("/summary", response_model=list[StockSummaryResponse])
def stock_summary(
    _current_user: ViewUser,
    db: DBSession,
    material_id: int | None = None,
    group_by: Literal["material", "name"] = "material",
) -> list[StockSummaryResponse]:
    return list_stock_summary(db, material_id, group_by)


@router.get("/issuable-packages", response_model=list[IssuablePackageResponse])
def stock_issuable_packages(
    _current_user: ViewUser, db: DBSession
) -> list[IssuablePackageResponse]:
    return list_issuable_packages(db)


@router.get("/lots", response_model=list[StockLotResponse])
def stock_lots(
    _current_user: ViewUser,
    db: DBSession,
    material_id: int | None = None,
    lot_id: int | None = None,
    lot_number: str | None = None,
    status: LotStatus | None = None,
    material_name: str | None = None,
) -> list[StockLotResponse]:
    return list_stock_lots(db, material_id, lot_id, lot_number, status, material_name)


@router.get("/packages", response_model=list[StockPackageResponse])
def stock_packages(
    _current_user: ViewUser,
    db: DBSession,
    material_id: int | None = None,
    lot_id: int | None = None,
    lot_number: str | None = None,
    status: PackageStatus | None = None,
    material_name: str | None = None,
) -> list[StockPackageResponse]:
    return list_stock_packages(
        db, material_id, lot_id, lot_number, status, material_name
    )
