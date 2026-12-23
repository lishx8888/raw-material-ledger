from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.enums import SupplierCategory
from app.models.supplier import Supplier
from app.services.supplier_licenses import license_file_path


_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')
CATEGORY_LABELS = {
    SupplierCategory.RAW: "原料",
    SupplierCategory.PACKAGING: "包材",
}


def _safe_filename_part(value: str | None, fallback: str) -> str:
    cleaned = _INVALID_FILENAME_CHARS.sub("_", (value or "").strip()).strip(" ._")
    return cleaned[:80] or fallback


def _format_datetime(value: datetime | None) -> str:
    if value is None:
        return ""
    timezone = get_settings().timezone
    aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone)
    return aware.astimezone(timezone).strftime("%Y-%m-%d %H:%M:%S")


def supplier_export_filename(supplier_category: SupplierCategory | None) -> str:
    date_text = datetime.now(get_settings().timezone).strftime("%Y%m%d")
    if supplier_category == SupplierCategory.RAW:
        label = "原料供应商"
    elif supplier_category == SupplierCategory.PACKAGING:
        label = "包材供应商"
    else:
        label = "全部供应商"
    return f"供应商台账_{label}_{date_text}.zip"


def build_supplier_export_zip(
    db: Session,
    *,
    keyword: str | None = None,
    supplier_category: SupplierCategory | None = None,
    is_active: bool | None = None,
) -> tuple[bytes, int, int]:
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
    suppliers = list(
        db.scalars(statement.order_by(Supplier.supplier_category, Supplier.name, Supplier.id)).all()
    )

    output = io.BytesIO()
    license_count = 0
    used_names: set[str] = set()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        csv_buffer = io.StringIO(newline="")
        writer = csv.writer(csv_buffer)
        writer.writerow(
            [
                "供应商类别",
                "供应商名称",
                "联系方式",
                "地址",
                "备注",
                "营业执照",
                "状态",
                "更新时间",
            ]
        )
        for supplier in suppliers:
            license_note = "未上传"
            if supplier.license_stored_name:
                path = license_file_path(supplier.license_stored_name)
                if path.is_file():
                    suffix = (
                        Path(supplier.license_file_name or supplier.license_stored_name).suffix.lower()
                        or path.suffix.lower()
                    )
                    base_name = _safe_filename_part(
                        supplier.name, f"供应商{supplier.id}"
                    )
                    filename = f"{base_name}{suffix}"
                    if filename in used_names:
                        filename = f"{base_name}_{supplier.id}{suffix}"
                    used_names.add(filename)
                    archive.write(path, f"营业执照/{filename}")
                    license_count += 1
                    license_note = f"已导出：营业执照/{filename}"
                else:
                    license_note = "附件文件缺失"
            writer.writerow(
                [
                    CATEGORY_LABELS.get(supplier.supplier_category, "原料"),
                    supplier.name,
                    supplier.contact or "",
                    supplier.address or "",
                    supplier.remark or "",
                    license_note,
                    "启用" if supplier.is_active else "停用",
                    _format_datetime(supplier.updated_at),
                ]
            )
        archive.writestr(
            "供应商清单.csv", csv_buffer.getvalue().encode("utf-8-sig")
        )
    return output.getvalue(), len(suppliers), license_count
