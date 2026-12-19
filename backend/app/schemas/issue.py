from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import IssueStatus, PackageStatus
from app.schemas.inventory import PackageResponse
from app.schemas.material import MaterialResponse


class IssueQuantityBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material_id: int = Field(gt=0)
    requested_weight: Decimal = Field(gt=0, max_digits=14, decimal_places=3)


class IssuePreviewCreate(IssueQuantityBase):
    issued_at: datetime | None = None


class IssueCreate(IssueQuantityBase):
    request_id: str = Field(min_length=1, max_length=100)
    issued_at: datetime | None = None
    remark: str | None = Field(default=None, max_length=500)
    restore_return_id: int | None = Field(default=None, gt=0)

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


class ReturnCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=100)
    returned_at: datetime | None = None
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


class SampleAdjustmentResponse(BaseModel):
    sample_record_id: int
    lot_id: int
    lot_number: str
    previous_sampled_at: datetime
    adjusted_sampled_at: datetime


class IssuePreviewPackage(BaseModel):
    sequence_no: int
    package_id: int
    package_no: int
    lot_id: int
    lot_number: str
    expiry_date: date
    opened: bool
    current_weight: Decimal
    issue_weight: Decimal


class IssuePreviewResponse(BaseModel):
    material: MaterialResponse
    requested_weight: Decimal
    total_available_weight: Decimal
    actual_weight: Decimal
    expected_return_weight: Decimal
    shortage_weight: Decimal
    can_issue: bool
    packages: list[IssuePreviewPackage]
    sample_adjustments: list[SampleAdjustmentResponse] = []


class IssuePackageResponse(BaseModel):
    sequence_no: int
    package_id: int
    package_no: int
    lot_id: int
    lot_number: str
    expiry_date: date | None
    weight: Decimal
    current_weight: Decimal
    opened: bool
    status: PackageStatus


class ReturnResponse(BaseModel):
    id: int
    order_no: str
    request_id: str
    issue_order_id: int | None
    issue_order_no: str
    issue_requested_weight: Decimal | None
    issue_issued_at: datetime | None
    pending_reentry: bool
    material: MaterialResponse
    lot_id: int
    lot_number: str
    expiry_date: date | None
    return_weight: Decimal
    returned_at: datetime
    operator_id: int
    operator_name: str
    remark: str | None
    returned_package: PackageResponse | None


class IssueResponse(BaseModel):
    id: int
    order_no: str
    request_id: str
    status: IssueStatus
    pending_reentry: bool
    material: MaterialResponse
    requested_weight: Decimal
    actual_weight: Decimal
    expected_return_weight: Decimal
    returned_weight: Decimal
    applicant_id: int
    applicant_name: str
    issuer_id: int | None
    issuer_name: str | None
    issued_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    remark: str | None
    packages: list[IssuePackageResponse]
    return_order: ReturnResponse | None
    sample_adjustments: list[SampleAdjustmentResponse] = []
