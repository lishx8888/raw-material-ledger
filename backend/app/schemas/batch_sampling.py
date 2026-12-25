import re
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.operator_fields import OperatorPayloadFields

MAX_BATCH_SAMPLE_ITEMS = 200


class BatchSampleItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inbound_id: int = Field(gt=0)
    request_id: str = Field(min_length=1, max_length=100)
    package_id: int = Field(gt=0)
    sample_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )
    sampled_at: datetime | None = None

    @field_validator("request_id")
    @classmethod
    def normalize_request_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("request_id 不能为空")
        return value


class BatchSampleCreate(OperatorPayloadFields, BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: str = Field(min_length=1, max_length=50)
    items: list[BatchSampleItem] = Field(
        min_length=1, max_length=MAX_BATCH_SAMPLE_ITEMS
    )
    remark: str | None = Field(default=None, max_length=500)

    @field_validator("batch_id")
    @classmethod
    def normalize_batch_id(cls, value: str) -> str:
        value = value.strip()
        if not value or not re.fullmatch(r"[A-Za-z0-9._-]{1,50}", value):
            raise ValueError("批次标识格式不正确")
        return value

    @field_validator("remark")
    @classmethod
    def normalize_remark(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class BatchSampleItemResult(BaseModel):
    inbound_id: int
    inbound_order_no: str
    lot_number: str
    material_name: str
    existing: bool = False


class BatchSampleResponse(BaseModel):
    total_rows: int
    rows: list[BatchSampleItemResult] = Field(default_factory=list)
