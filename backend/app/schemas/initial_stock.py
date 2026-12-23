from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import MaterialType
from app.schemas.operator_fields import OperatorPayloadFields


class InitialStockPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weight: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    opened: bool = False


class InitialStockCreate(OperatorPayloadFields, BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    material_id: int = Field(gt=0)
    lot_number: str = Field(min_length=1, max_length=100)
    package_weight: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    supplier: str = Field(min_length=1, max_length=128)
    production_date: date | None = None
    expiry_date: date
    received_at: datetime | None = None
    remark: str | None = Field(default=None, max_length=500)
    packaging_mode: MaterialType | None = None
    packages: list[InitialStockPackage] = Field(min_length=1, max_length=10000)

    @field_validator("request_id", "lot_number", "supplier")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("必填文本不能为空")
        return value

    @field_validator("remark")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @model_validator(mode="after")
    def validate_dates(self) -> "InitialStockCreate":
        if self.production_date and self.expiry_date < self.production_date:
            raise ValueError("有效期不能早于生产日期")
        return self
