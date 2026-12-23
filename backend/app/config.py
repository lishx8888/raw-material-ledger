from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "原料台账系统"
    app_env: str = "development"
    app_timezone: str = "Asia/Shanghai"
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/raw_material_ledger"
    )
    jwt_secret_key: str = Field(
        default="development-only-change-me-before-production", min_length=32
    )
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=480, ge=1, le=10080)
    admin_username: str = "admin"
    admin_password: str = ""
    admin_full_name: str = "系统管理员"
    upload_dir: str = "uploads"

    @field_validator("app_timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"未知时区: {value}") from exc
        return value

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()
