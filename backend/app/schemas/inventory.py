from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import InboundStatus, LotStatus, MaterialType, PackageStatus
from app.schemas.material import MaterialResponse
from app.schemas.operator_fields import OperatorPayloadFields


class InboundCreate(OperatorPayloadFields, BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    material_id: int = Field(gt=0)
    lot_number: str = Field(min_length=1, max_length=100)
    supplier: str = Field(min_length=1, max_length=128)
    production_date: date | None = None
    expiry_date: date
    received_at: datetime | None = None
    remark: str | None = Field(default=None, max_length=500)
    packaging_mode: MaterialType | None = None
    package_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )
    package_count: int | None = Field(default=None, gt=0, le=100000)
    actual_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )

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
    def validate_dates_and_quantity(self) -> "InboundCreate":
        if self.production_date and self.expiry_date < self.production_date:
            raise ValueError("有效期不能早于生产日期")
        package_fields = (self.package_weight, self.package_count)
        if any(value is not None for value in package_fields) and not all(
            value is not None for value in package_fields
        ):
            raise ValueError("请同时提供包装规格和包装数量")
        if self.actual_weight is not None and any(
            value is not None for value in package_fields
        ):
            raise ValueError("实际重量不能与包装规格或包装数量同时提供")
        if self.actual_weight is None and all(
            value is None for value in package_fields
        ):
            raise ValueError("请提供包装规格和包装数量（单独包装数量填 1）")
        return self


class SampleCreate(OperatorPayloadFields, BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    package_id: int = Field(gt=0)
    sample_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )
    sampled_at: datetime | None = None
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


class InboundUpdate(OperatorPayloadFields, BaseModel):
    """入库单更正：可调整批号、日期、业务时间、数量与实际操作人，期初单不支持。"""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=500)
    lot_number: str | None = Field(default=None, min_length=1, max_length=100)
    supplier: str | None = Field(default=None, min_length=1, max_length=128)
    received_at: datetime | None = None
    production_date: date | None = None
    expiry_date: date | None = None
    package_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )
    package_count: int | None = Field(default=None, gt=0, le=100000)
    actual_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )

    @field_validator("request_id", "reason")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("必填文本不能为空")
        return value

    @field_validator("lot_number")
    @classmethod
    def normalize_lot_number(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("原料/包材批号不能为空")
        return value

    @field_validator("supplier")
    @classmethod
    def normalize_supplier(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("供应商不能为空")
        return value

    @model_validator(mode="after")
    def validate_quantity(self) -> "InboundUpdate":
        package_fields = (self.package_weight, self.package_count)
        if self.actual_weight is not None and any(
            value is not None for value in package_fields
        ):
            raise ValueError("实际重量不能与包装规格或包装数量同时提供")
        if (
            self.production_date is not None
            and self.expiry_date is not None
            and self.expiry_date < self.production_date
        ):
            raise ValueError("有效期不能早于生产日期")
        editable = {
            "lot_number",
            "supplier",
            "received_at",
            "production_date",
            "expiry_date",
            "package_weight",
            "package_count",
            "actual_weight",
            "operator_employee_id",
            "operator_name",
        }
        if not (editable & self.model_fields_set):
            raise ValueError("请至少提供一项需要更正的内容")
        return self


class SampleUpdate(OperatorPayloadFields, BaseModel):
    """取样记录更正：业务时间、取样量、取样包装与实际操作人。"""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=500)
    sampled_at: datetime | None = None
    sample_weight: Decimal | None = Field(
        default=None, gt=0, max_digits=14, decimal_places=3
    )
    package_id: int | None = Field(default=None, gt=0)

    @field_validator("request_id", "reason")
    @classmethod
    def normalize_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("必填文本不能为空")
        return value

    @model_validator(mode="after")
    def validate_payload(self) -> "SampleUpdate":
        if all(
            value is None
            for value in (
                self.sampled_at,
                self.sample_weight,
                self.package_id,
                self.operator_employee_id,
                self.operator_name,
            )
        ):
            raise ValueError("请至少提供一项需要更正的内容")
        return self


class PackageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lot_id: int
    package_no: int
    initial_weight: Decimal
    current_weight: Decimal
    opened: bool
    status: PackageStatus


class SampleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    request_id: str
    lot_id: int
    package_id: int
    sample_weight: Decimal
    sampled_at: datetime
    operator_id: int
    operator_name: str
    operator_employee_id: int | None = None
    recorder_name: str | None = None
    remark: str | None
    pending_reentry: bool


class SampleRecordListItem(BaseModel):
    id: int
    request_id: str
    inbound_order_id: int | None
    inbound_order_no: str | None
    material: MaterialResponse
    lot_id: int
    lot_number: str
    package_id: int
    package_no: int | None
    sample_weight: Decimal
    sampled_at: datetime
    operator_id: int
    operator_name: str
    operator_employee_id: int | None = None
    recorder_name: str | None = None
    remark: str | None
    pending_reentry: bool


class LotResponse(BaseModel):
    id: int
    inbound_order_id: int | None
    pending_order_no: str | None = None
    pending_reentry: bool
    lot_number: str
    package_weight: Decimal
    packaging_mode: MaterialType
    status: LotStatus
    supplier: str | None
    production_date: date | None
    expiry_date: date | None
    remark: str | None
    total_weight: Decimal
    current_weight: Decimal
    package_count: int
    material: MaterialResponse


class LotDetailResponse(LotResponse):
    inbound_order_no: str | None
    packages: list[PackageResponse]
    sample: SampleResponse | None


class LotDeleteResponse(BaseModel):
    message: str


class InboundListResponse(BaseModel):
    id: int
    order_no: str
    request_id: str
    status: InboundStatus
    received_at: datetime
    remark: str | None
    operator_id: int
    operator_name: str
    operator_employee_id: int | None = None
    recorder_name: str | None = None
    created_at: datetime
    material: MaterialResponse
    lot_id: int
    lot_number: str
    lot_status: LotStatus
    package_weight: Decimal
    packaging_mode: MaterialType
    supplier: str | None
    production_date: date | None
    expiry_date: date | None
    total_weight: Decimal
    current_weight: Decimal
    package_count: int


class InboundDetailResponse(InboundListResponse):
    packages: list[PackageResponse]
    sample: SampleResponse | None
