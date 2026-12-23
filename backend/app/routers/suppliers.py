from typing import Annotated

from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.dependencies import DBSession, MasterDataUser, ViewUser
from app.models.enums import SupplierCategory
from app.models.supplier import Supplier
from app.schemas.supplier import (
    SupplierCreate,
    SupplierDeleteResponse,
    SupplierResponse,
    SupplierUpdate,
)
from app.services.supplier_exports import (
    build_supplier_export_zip,
    supplier_export_filename,
)
from app.services.supplier_licenses import (
    MAX_LICENSE_SIZE,
    delete_license_file,
    license_file_path,
    save_supplier_license,
)


router = APIRouter(prefix="/api/suppliers", tags=["供应商管理"])


@router.get("", response_model=list[SupplierResponse])
def list_suppliers(
    _current_user: ViewUser,
    db: DBSession,
    keyword: str | None = None,
    supplier_category: SupplierCategory | None = None,
    is_active: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> list[Supplier]:
    statement = select(Supplier)
    if keyword and keyword.strip():
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(
            or_(Supplier.name.ilike(pattern), Supplier.remark.ilike(pattern))
        )
    if supplier_category is not None:
        statement = statement.where(Supplier.supplier_category == supplier_category)
    if is_active is not None:
        statement = statement.where(Supplier.is_active == is_active)
    return list(
        db.scalars(
            statement.order_by(Supplier.name, Supplier.id).offset(offset).limit(limit)
        ).all()
    )


@router.get("/export")
def export_suppliers(
    _admin: MasterDataUser,
    db: DBSession,
    keyword: str | None = None,
    supplier_category: SupplierCategory | None = None,
    is_active: bool | None = None,
) -> Response:
    content, supplier_count, license_count = build_supplier_export_zip(
        db,
        keyword=keyword,
        supplier_category=supplier_category,
        is_active=is_active,
    )
    export_filename = supplier_export_filename(supplier_category)
    date_text = export_filename.split("_")[-1].replace(".zip", "")
    ascii_filename = f"suppliers_{date_text}.zip"
    return Response(
        content=content,
        media_type="application/zip",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{ascii_filename}"; '
                f"filename*=UTF-8''{quote(export_filename)}"
            ),
            "X-Export-Supplier-Count": str(supplier_count),
            "X-Export-License-Count": str(license_count),
        },
    )


@router.post("", response_model=SupplierResponse, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate, _admin: MasterDataUser, db: DBSession
) -> Supplier:
    supplier = Supplier(**payload.model_dump())
    db.add(supplier)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="供应商名称已存在"
        ) from None
    db.refresh(supplier)
    return supplier


@router.patch("/{supplier_id}", response_model=SupplierResponse)
def update_supplier(
    supplier_id: int,
    payload: SupplierUpdate,
    _admin: MasterDataUser,
    db: DBSession,
) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="供应商不存在")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(supplier, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="供应商名称已存在"
        ) from None
    db.refresh(supplier)
    return supplier


@router.post("/{supplier_id}/license", response_model=SupplierResponse)
def upload_supplier_license(
    supplier_id: int,
    _admin: MasterDataUser,
    db: DBSession,
    license: UploadFile = File(...),
) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="供应商不存在")
    try:
        content = license.file.read(MAX_LICENSE_SIZE + 1)
    finally:
        license.file.close()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="营业执照附件不能为空"
        )
    if len(content) > MAX_LICENSE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="营业执照附件不能超过 5MB",
        )
    original_name = Path(license.filename or "营业执照").name[:255] or "营业执照"
    try:
        stored_name, content_type, size = save_supplier_license(content, original_name)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from None
    old_stored_name = supplier.license_stored_name
    supplier.license_file_name = original_name
    supplier.license_stored_name = stored_name
    supplier.license_content_type = content_type
    supplier.license_size = size
    try:
        db.commit()
    except Exception:
        db.rollback()
        delete_license_file(stored_name)
        raise
    delete_license_file(old_stored_name)
    db.refresh(supplier)
    return supplier


@router.get("/{supplier_id}/license")
def download_supplier_license(
    supplier_id: int,
    _current_user: ViewUser,
    db: DBSession,
) -> FileResponse:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="供应商不存在")
    if not supplier.license_stored_name:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="供应商未上传营业执照附件"
        )
    path = license_file_path(supplier.license_stored_name)
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="营业执照附件文件不存在"
        )
    return FileResponse(
        path=path,
        media_type=supplier.license_content_type or "application/octet-stream",
    )


@router.delete("/{supplier_id}/license", response_model=SupplierResponse)
def remove_supplier_license(
    supplier_id: int, _admin: MasterDataUser, db: DBSession
) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="供应商不存在")
    old_stored_name = supplier.license_stored_name
    supplier.license_file_name = None
    supplier.license_stored_name = None
    supplier.license_content_type = None
    supplier.license_size = None
    db.commit()
    delete_license_file(old_stored_name)
    db.refresh(supplier)
    return supplier


@router.delete("/{supplier_id}", response_model=SupplierDeleteResponse)
def remove_supplier(
    supplier_id: int, _admin: MasterDataUser, db: DBSession
) -> SupplierDeleteResponse:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="供应商不存在")
    stored_name = supplier.license_stored_name
    db.delete(supplier)
    db.commit()
    delete_license_file(stored_name)
    return SupplierDeleteResponse(message="供应商已删除，历史入库批次的供应商记录不受影响")
