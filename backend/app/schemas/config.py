from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ConfigValueUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str = Field(min_length=1, max_length=200)


class ConfigResponse(BaseModel):
    key: str
    value: str
    default_value: str
    description: str
    is_configured: bool
    updated_at: datetime | None
