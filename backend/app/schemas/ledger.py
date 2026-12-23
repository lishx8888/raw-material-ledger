from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.models.enums import TransactionType
from app.schemas.material import MaterialResponse


class LedgerPackageDetailResponse(BaseModel):
    sequence_no: int
    lot_id: int
    lot_number: str
    package_id: int | None
    package_no: int | None
    initial_weight: Decimal | None
    weight: Decimal


class LedgerLotLineResponse(BaseModel):
    lot_id: int
    lot_number: str
    weight: Decimal
    balance_weight: Decimal | None = None


class LedgerEntryResponse(BaseModel):
    id: int
    transaction_no: str
    request_id: str
    root_transaction_id: int | None
    version_no: int
    is_current: bool
    replay_run_id: int | None
    transaction_type: TransactionType
    action_code: str
    action_name: str
    material: MaterialResponse
    quantity: Decimal
    requested_weight: Decimal | None = None
    expected_return_weight: Decimal | None = None
    occurred_at: datetime
    operator_id: int
    operator_name: str
    operator_employee_id: int | None = None
    recorder_name: str | None = None
    related_order_no: str | None
    remark: str | None
    packages: list[LedgerPackageDetailResponse]
    balance_weight: Decimal | None = None
    lot_lines: list[LedgerLotLineResponse] = []


class LatestLedgerMaterialResponse(BaseModel):
    material_id: int
    material_name: str
    material_code: str
    occurred_at: datetime
