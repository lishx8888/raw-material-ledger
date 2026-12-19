from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import MaterialType


class MaterialValidators:
    @field_validator("code", check_fields=False)
    @classmethod
    def normalize_code(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip().upper()
        if not value:
            raise ValueError("原料编码不能为空")
        return value

    @field_validator("name", check_fields=False)
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("原料名称不能为空")
        return value

    @field_validator("unit", check_fields=False)
    @classmethod
    def normalize_unit(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip().lower()
        if not value:
            raise ValueError("单位不能为空")
        return value

    @field_validator("specification", "supplier", check_fields=False)
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class MaterialCreate(MaterialValidators, BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=128)
    material_type: MaterialType
    default_package_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )
    specification: str | None = Field(default=None, max_length=255)
    supplier: str | None = Field(default=None, max_length=128)
    unit: str = Field(default="kg", min_length=1, max_length=16)
    is_active: bool = True


class MaterialUpdate(MaterialValidators, BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = Field(default=None, min_length=1, max_length=64)
    name: str | None = Field(default=None, min_length=1, max_length=128)
    material_type: MaterialType | None = None
    default_package_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )
    specification: str | None = Field(default=None, max_length=255)
    supplier: str | None = Field(default=None, max_length=128)
    unit: str | None = Field(default=None, min_length=1, max_length=16)
    is_active: bool | None = None

    @model_validator(mode="after")
    def reject_required_nulls(self) -> "MaterialUpdate":
        required_fields = {"code", "name", "material_type", "unit", "is_active"}
        if any(
            field in self.model_fields_set and getattr(self, field) is None
            for field in required_fields
        ):
            raise ValueError("原料编码、名称、类型、单位和启停状态不能为 null")
        return self


class MaterialResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    material_type: MaterialType
    default_package_weight: Decimal | None
    specification: str | None
    supplier: str | None
    unit: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
