from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.employee import OPERATION_TYPES


def normalize_responsible_operations(value: list[str]) -> list[str]:
    normalized: set[str] = set()
    for item in value:
        code = str(item).strip().upper()
        if code not in OPERATION_TYPES:
            raise ValueError(f"不支持的操作类型：{item}")
        normalized.add(code)
    return [code for code in OPERATION_TYPES if code in normalized]


class EmployeeValidators:
    @field_validator("name", check_fields=False)
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("员工姓名不能为空")
        return value

    @field_validator("employee_no", "position", "remark", check_fields=False)
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("responsible_operations", check_fields=False)
    @classmethod
    def normalize_operations(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_responsible_operations(value)


class EmployeeCreate(EmployeeValidators, BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    employee_no: str | None = Field(default=None, max_length=50)
    position: str | None = Field(default=None, max_length=100)
    hire_date: date
    leave_date: date | None = None
    responsible_operations: list[str] = Field(default_factory=list)
    remark: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_period(self) -> "EmployeeCreate":
        if self.leave_date is not None and self.leave_date < self.hire_date:
            raise ValueError("离职日期不能早于入职日期")
        return self


class EmployeeUpdate(EmployeeValidators, BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=100)
    employee_no: str | None = Field(default=None, max_length=50)
    position: str | None = Field(default=None, max_length=100)
    hire_date: date | None = None
    leave_date: date | None = None
    responsible_operations: list[str] | None = None
    remark: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def reject_required_nulls(self) -> "EmployeeUpdate":
        required_fields = {"name", "hire_date"}
        if any(
            field in self.model_fields_set and getattr(self, field) is None
            for field in required_fields
        ):
            raise ValueError("员工姓名和入职日期不能为 null")
        return self


class EmployeeDeleteResponse(BaseModel):
    message: str


class EmployeeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    employee_no: str | None
    position: str | None = None
    hire_date: date
    leave_date: date | None
    responsible_operations: list[str] = Field(default_factory=list)
    remark: str | None
    created_at: datetime
    updated_at: datetime


class OperationDefaultUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation_type: str = Field(min_length=1, max_length=30)
    employee_id: int | None = Field(default=None, gt=0)


class OperationDefaultsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    defaults: list[OperationDefaultUpdate]


class OperationDefaultResponse(BaseModel):
    operation_type: str
    employee_id: int | None
    employee_name: str | None


class EffectiveOperationDefaultResponse(BaseModel):
    operation_type: str
    employee_id: int | None
    employee_name: str | None
    source: str
