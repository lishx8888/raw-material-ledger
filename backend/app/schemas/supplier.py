from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import SupplierCategory


class SupplierValidators:
    @field_validator("name", check_fields=False)
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("供应商名称不能为空")
        return value

    @field_validator("address", "contact", "remark", check_fields=False)
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class SupplierCreate(SupplierValidators, BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=128)
    supplier_category: SupplierCategory = SupplierCategory.RAW
    address: str | None = Field(default=None, max_length=255)
    contact: str | None = Field(default=None, max_length=128)
    remark: str | None = Field(default=None, max_length=500)
    is_active: bool = True


class SupplierUpdate(SupplierValidators, BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=128)
    supplier_category: SupplierCategory | None = None
    address: str | None = Field(default=None, max_length=255)
    contact: str | None = Field(default=None, max_length=128)
    remark: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None

    @model_validator(mode="after")
    def reject_required_nulls(self) -> "SupplierUpdate":
        required_fields = {"name", "supplier_category", "is_active"}
        if any(
            field in self.model_fields_set and getattr(self, field) is None
            for field in required_fields
        ):
            raise ValueError("供应商名称和启停状态不能为 null")
        return self


class SupplierDeleteResponse(BaseModel):
    message: str


class SupplierResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    supplier_category: SupplierCategory = SupplierCategory.RAW
    address: str | None
    contact: str | None
    remark: str | None
    license_file_name: str | None
    license_content_type: str | None
    license_size: int | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
