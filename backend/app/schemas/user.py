from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import Role
from app.permissions import normalize_permissions


def normalize_username(value: str) -> str:
    return value.strip().lower() if isinstance(value, str) else value


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[a-z0-9][a-z0-9_.-]*$",
    )
    full_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)
    role: Role = Role.VIEWER
    permissions: list[str] | None = None
    is_active: bool = True
    employee_id: int | None = Field(default=None, gt=0)

    _normalize_username = field_validator("username", mode="before")(normalize_username)

    @field_validator("permissions")
    @classmethod
    def normalize_user_permissions(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_permissions(value)

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("姓名不能为空")
        return value


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=100)
    role: Role | None = None
    permissions: list[str] | None = None
    is_active: bool | None = None
    employee_id: int | None = Field(default=None, gt=0)

    @field_validator("permissions")
    @classmethod
    def normalize_user_permissions(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return normalize_permissions(value)

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("姓名不能为空")
        return value

    @model_validator(mode="after")
    def reject_explicit_nulls(self) -> "UserUpdate":
        if any(
            field != "employee_id" and getattr(self, field) is None
            for field in self.model_fields_set
        ):
            raise ValueError("修改字段不能为 null")
        return self


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    full_name: str
    role: Role
    permissions: list[str] = []
    is_active: bool
    employee_id: int | None = None
    employee_name: str | None = None
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None
