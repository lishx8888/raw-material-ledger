import re
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.operator_fields import OperatorPayloadFields

MAX_BATCH_RETURN_ITEMS = 200


class BatchReturnItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_id: int = Field(gt=0)
    request_id: str = Field(min_length=1, max_length=100)
    returned_at: datetime | None = None
    return_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )

    @field_validator("request_id")
    @classmethod
    def normalize_request_id(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("request_id 不能为空")
        return value


class BatchReturnCreate(OperatorPayloadFields, BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: str = Field(min_length=1, max_length=50)
    items: list[BatchReturnItem] = Field(
        min_length=1, max_length=MAX_BATCH_RETURN_ITEMS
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


class BatchReturnItemResult(BaseModel):
    issue_id: int
    issue_order_no: str
    return_order_no: str
    existing: bool = False


class BatchReturnResponse(BaseModel):
    total_rows: int
    rows: list[BatchReturnItemResult] = Field(default_factory=list)
