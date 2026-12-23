from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PickingListRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_ids: list[int] = Field(min_length=1, max_length=200)

    @field_validator("order_ids")
    @classmethod
    def validate_order_ids(cls, value: list[int]) -> list[int]:
        if any(item <= 0 for item in value):
            raise ValueError("领用单 ID 必须大于0")
        return value


class PickingListRow(BaseModel):
    index: int
    issue_id: int
    order_no: str
    material_id: int
    material_name: str
    material_code: str
    unit: str
    is_packaging: bool
    lot_id: int
    lot_number: str
    requested_weight: Decimal
    issued_weight: Decimal
    return_weight: Decimal


class PickingListResponse(BaseModel):
    rows: list[PickingListRow] = Field(default_factory=list)
