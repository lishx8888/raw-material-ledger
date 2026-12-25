from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response

from app.dependencies import CurrentUser, DBSession
from app.permissions import Permission, user_has_permission
from app.schemas.bulk_import import (
    BulkImportCommitResponse,
    BulkImportPreviewResponse,
)
from app.services.bulk_imports import (
    MAX_IMPORT_FILE_SIZE,
    OPERATION_LABELS,
    build_import_template,
    commit_bulk_import,
    preview_bulk_import,
)
from app.services.data_imports import (
    DATA_OPERATION_LABELS,
    build_data_import_template,
    commit_data_import,
    preview_data_import,
)


router = APIRouter(prefix="/api/bulk-imports", tags=["批量导入"])


OPERATION_PERMISSIONS = {
    "inbound": Permission.INBOUND_CREATE,
    "issue": Permission.ISSUE_CREATE,
    "material": Permission.MASTER_MANAGE,
    "supplier": Permission.MASTER_MANAGE,
    "employee": Permission.MASTER_MANAGE,
}


def _ensure_operation(operation: str, user: CurrentUser) -> str:
    code = operation.strip().lower()
    if code not in OPERATION_PERMISSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不支持的批量导入操作，仅支持 inbound、issue、material、supplier 或 employee",
        )
    permission = OPERATION_PERMISSIONS[code]
    if not user_has_permission(user, permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="没有执行此操作的权限",
        )
    return code


def _read_upload(file: UploadFile) -> tuple[str, bytes]:
    filename = (file.filename or "").strip()
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="请选择要导入的表格文件"
        )
    try:
        content = file.file.read(MAX_IMPORT_FILE_SIZE + 1)
    finally:
        file.file.close()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="导入文件不能为空"
        )
    if len(content) > MAX_IMPORT_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="导入文件不能超过 5MB",
        )
    return filename, content


@router.get("/templates/{operation}")
def download_import_template(
    operation: str, current_user: CurrentUser
) -> Response:
    code = _ensure_operation(operation, current_user)
    try:
        if code in OPERATION_LABELS:
            content, filename = build_import_template(code)
        else:
            content, filename = build_data_import_template(code)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    ascii_filename = f"{code}_import_template.xlsx"
    return Response(
        content=content,
        media_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_filename}"; '
                f"filename*=UTF-8''{quote(filename)}"
            )
        },
    )


@router.post("/{operation}/preview", response_model=BulkImportPreviewResponse)
def preview_import(
    operation: str,
    current_user: CurrentUser,
    db: DBSession,
    file: UploadFile = File(...),
) -> BulkImportPreviewResponse:
    code = _ensure_operation(operation, current_user)
    filename, content = _read_upload(file)
    try:
        if code in OPERATION_LABELS:
            result = preview_bulk_import(db, code, filename, content, current_user)
        else:
            result = preview_data_import(db, code, filename, content, current_user)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    return BulkImportPreviewResponse(**result)


@router.post("/{operation}/commit", response_model=BulkImportCommitResponse)
def commit_import(
    operation: str,
    current_user: CurrentUser,
    db: DBSession,
    batch_id: Annotated[str, Form(...)],
    file: UploadFile = File(...),
) -> BulkImportCommitResponse:
    code = _ensure_operation(operation, current_user)
    filename, content = _read_upload(file)
    try:
        if code in OPERATION_LABELS:
            result = commit_bulk_import(
                db, code, filename, content, batch_id, current_user
            )
        else:
            result = commit_data_import(
                db, code, filename, content, batch_id, current_user
            )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    return BulkImportCommitResponse(**result)
