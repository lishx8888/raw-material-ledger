from typing import Any, Literal

from pydantic import BaseModel, Field


class BulkImportRowPreview(BaseModel):
    row_number: int
    status: Literal["valid", "error", "unchecked"]
    errors: list[str] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None


class BulkImportPreviewResponse(BaseModel):
    operation: str
    filename: str
    total_rows: int
    valid_rows: int
    error_rows: int
    unchecked_rows: int = 0
    can_commit: bool
    rows: list[BulkImportRowPreview] = Field(default_factory=list)


class BulkImportCommitRow(BaseModel):
    row_number: int
    order_no: str
    order_id: int | None = None
    existing: bool = False


class BulkImportCommitResponse(BaseModel):
    operation: str
    total_rows: int
    rows: list[BulkImportCommitRow] = Field(default_factory=list)
