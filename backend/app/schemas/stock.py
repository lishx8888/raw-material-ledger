from datetime import date
from decimal import Decimal

from pydantic import BaseModel

from app.models.enums import LotStatus, PackageStatus
from app.schemas.material import MaterialResponse


class StockSummaryResponse(BaseModel):
    material: MaterialResponse
    available_weight: Decimal
    pending_sample_weight: Decimal
    issued_unreturned_weight: Decimal
    expired_weight: Decimal
    total_weight: Decimal


class StockLotResponse(BaseModel):
    id: int
    lot_number: str
    status: LotStatus
    package_weight: Decimal
    supplier: str | None
    production_date: date | None
    expiry_date: date | None
    material: MaterialResponse
    available_weight: Decimal
    pending_sample_weight: Decimal
    expired_weight: Decimal
    stock_weight: Decimal
    package_count: int


class StockPackageResponse(BaseModel):
    id: int
    package_no: int
    lot_id: int
    lot_number: str
    expiry_date: date | None
    material: MaterialResponse
    initial_weight: Decimal
    current_weight: Decimal
    opened: bool
    status: PackageStatus
