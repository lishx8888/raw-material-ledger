from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.operator_fields import OperatorPayloadFields
from app.schemas.stock import StockLotResponse


class LotExpireCreate(OperatorPayloadFields, BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    expired_at: datetime | None = None
    remark: str | None = Field(default=None, max_length=500)

    @field_validator("request_id")
    @classmethod
    def normalize_request_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("request_id 不能为空")
        return value

    @field_validator("remark")
    @classmethod
    def normalize_remark(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class ExpiryLotResponse(BaseModel):
    lot: StockLotResponse
    days_to_expiry: int
    expiry_status: Literal["EXPIRING", "EXPIRED_PENDING", "EXPIRED_PROCESSED"]
    pending_processing: bool


class DashboardResponse(BaseModel):
    pending_inbound_count: int
    pending_return_count: int
    expiring_lot_count: int
    expired_weight: Decimal
    available_weight: Decimal


class DeletionResponse(BaseModel):
    message: str
    pending_inbound_count: int = 0
    pending_sample_count: int = 0
    pending_issue_count: int = 0
    pending_return_count: int = 0
