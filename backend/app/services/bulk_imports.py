from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.employee import Employee
from app.models.enums import MaterialCategory, PackagingKind
from app.models.inventory import Material
from app.models.supplier import Supplier
from app.models.transaction import InboundOrder, IssueOrder
from app.models.user import User
from app.permissions import Permission, user_has_permission
from app.schemas.issue import IssueCreate
from app.schemas.inventory import InboundCreate
from app.services.inbounds import MAX_QUANTITY, business_now
from app.services.issues import create_issue
from app.services.operators import effective_default_operator, business_today
from app.services.inbounds import create_inbound


MAX_IMPORT_ROWS = 200
MAX_IMPORT_FILE_SIZE = 5 * 1024 * 1024
OPERATION_LABELS = {"inbound": "入库", "issue": "领用"}

INBOUND_HEADERS = [
    "物料名称",
    "物料编码",
    "批号",
    "包装规格",
    "包装数量",
    "供应商",
    "生产日期",
    "有效期",
    "入库时间",
    "操作人",
    "备注",
]
ISSUE_HEADERS = [
    "物料名称",
    "物料编码",
    "需求量",
    "领用时间",
    "领用操作人",
    "备注",
]

INBOUND_ALIASES = {
    "物料名称": "material_name",
    "原料名称": "material_name",
    "物料编码": "material_code",
    "原料编码": "material_code",
    "批号": "lot_number",
    "原料批号": "lot_number",
    "包材批号": "lot_number",
    "原料/包材批号": "lot_number",
    "包装规格": "package_weight",
    "包装规格(kg/包)": "package_weight",
    "包装规格（kg/包）": "package_weight",
    "包装规格(pc/包)": "package_weight",
    "包装规格（pc/包）": "package_weight",
    "包装数量": "package_count",
    "包装数量(包)": "package_count",
    "包装数量（包）": "package_count",
    "包数": "package_count",
    "供应商": "supplier",
    "本批次供应商": "supplier",
    "生产日期": "production_date",
    "有效期": "expiry_date",
    "入库时间": "received_at",
    "业务时间": "received_at",
    "操作人": "operator",
    "入库操作人": "operator",
    "备注": "remark",
}
ISSUE_ALIASES = {
    "物料名称": "material_name",
    "原料名称": "material_name",
    "物料编码": "material_code",
    "原料编码": "material_code",
    "需求量": "requested_weight",
    "生产需求量": "requested_weight",
    "生产需求量d": "requested_weight",
    "领用时间": "issued_at",
    "业务时间": "issued_at",
    "操作人": "operator",
    "领用操作人": "operator",
    "领料人": "operator",
    "备注": "remark",
}


@dataclass
class ParsedRow:
    row_number: int
    fields: dict[str, Any]
    errors: list[str]
    material: Material | None = None


def _normalize_header(value: Any) -> str:
    text = str(value or "").strip().lower()
    return re.sub(r"[\s*]+", "", text)


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _format_decimal(value: Decimal | None) -> str:
    if value is None:
        return ""
    return format(value, "f")


def _format_dt(value: datetime | None) -> str:
    if value is None:
        return ""
    timezone = get_settings().timezone
    aware = value if value.tzinfo is not None else value.replace(tzinfo=timezone)
    return aware.astimezone(timezone).strftime("%Y-%m-%d %H:%M:%S")


def _parse_date_value(value: Any, label: str, *, required: bool = False) -> date | None:
    if _is_blank(value):
        if required:
            raise ValueError(f"{label}不能为空")
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"{label}格式应为 YYYY-MM-DD")


def _parse_datetime_value(value: Any, label: str) -> datetime | None:
    if _is_blank(value):
        return None
    timezone = get_settings().timezone
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, datetime.min.time())
    else:
        text = str(value).strip()
        parsed = None
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d %H:%M",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M",
        ):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if parsed is None:
            try:
                parsed = datetime.fromisoformat(text)
            except ValueError:
                raise ValueError(f"{label}格式应为 YYYY-MM-DD HH:mm:ss") from None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone)
    return parsed.astimezone(timezone)


def _parse_decimal_value(value: Any, label: str) -> Decimal | None:
    if _is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{label}必须为数字")
    text = str(value).strip().replace(",", "")
    try:
        parsed = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"{label}必须为数字") from None
    if not parsed.is_finite():
        raise ValueError(f"{label}必须为数字")
    if parsed.as_tuple().exponent < -3:
        raise ValueError(f"{label}最多保留三位小数")
    return parsed


def _parse_int_value(value: Any, label: str) -> int | None:
    if _is_blank(value):
        return None
    if isinstance(value, bool):
        raise ValueError(f"{label}必须为整数")
    try:
        parsed = Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError(f"{label}必须为整数") from None
    if not parsed.is_finite() or parsed != parsed.to_integral_value():
        raise ValueError(f"{label}必须为整数")
    return int(parsed)


def _latest_daily_time(hour: int) -> datetime:
    now = business_now()
    candidate = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if candidate > now:
        candidate -= timedelta(days=1)
    return candidate


def _default_issue_datetime(material: Material) -> datetime:
    if (
        material.material_category == MaterialCategory.PACKAGING
        and material.packaging_kind == PackagingKind.OUTER
    ):
        return _latest_daily_time(8)
    return _latest_daily_time(17)


def _issue_operation_type(material: Material) -> str:
    if material.material_category == MaterialCategory.PACKAGING:
        if material.packaging_kind == PackagingKind.INNER:
            return "ISSUE_INNER"
        return "ISSUE_OUTER"
    return "ISSUE_RAW"


def _resolve_material(
    db: Session,
    name_text: str,
    code_text: str,
    *,
    allow_same_name_group: bool,
) -> Material:
    name = name_text.strip()
    code = code_text.strip().upper()
    material: Material | None = None
    if code:
        material = db.scalar(
            select(Material).where(func.upper(Material.code) == code)
        )
        if material is None:
            raise ValueError(f"物料编码不存在：{code_text.strip()}")
        if name and material.name.strip().lower() != name.lower():
            raise ValueError("物料编码与物料名称不匹配")
        if not material.is_active:
            raise ValueError(f"物料已停用：{material.code}")
        return material
    if not name:
        raise ValueError("物料名称和物料编码至少填写一项")
    matches = list(
        db.scalars(
            select(Material)
            .where(func.lower(func.trim(Material.name)) == name.lower())
            .order_by(Material.id)
        ).all()
    )
    if not matches:
        raise ValueError(f"物料名称不存在：{name_text.strip()}")
    if allow_same_name_group:
        active = [item for item in matches if item.is_active]
        if not active:
            raise ValueError(f"物料已停用：{name_text.strip()}")
        return active[0]
    if len(matches) > 1:
        raise ValueError("同名物料存在多个编码，请填写物料编码")
    material = matches[0]
    if not material.is_active:
        raise ValueError(f"物料已停用：{material.code}")
    return material


def _resolve_operator_fields(
    db: Session,
    recorder: User,
    operator_text: str,
    operation_type: str,
    on_date: date,
) -> tuple[dict[str, Any], str]:
    text = operator_text.strip()
    if not text:
        effective = effective_default_operator(
            db, operation_type, on_date, recorder
        )
        if effective.employee_id is not None:
            return (
                {"operator_employee_id": effective.employee_id, "operator_name": None},
                effective.employee_name or "",
            )
        return (
            {"operator_employee_id": None, "operator_name": effective.employee_name},
            effective.employee_name or "",
        )
    if len(text) > 100:
        raise ValueError("操作人姓名不能超过100个字符")
    by_no = db.scalar(select(Employee).where(Employee.employee_no == text))
    if by_no is not None:
        return (
            {"operator_employee_id": by_no.id, "operator_name": None},
            by_no.name,
        )
    matches = list(db.scalars(select(Employee).where(Employee.name == text)).all())
    if len(matches) > 1:
        raise ValueError("操作人存在重名，请填写工号")
    if len(matches) == 1:
        return (
            {"operator_employee_id": matches[0].id, "operator_name": None},
            matches[0].name,
        )
    return (
        {"operator_employee_id": None, "operator_name": text},
        text,
    )


def _read_table(
    filename: str,
    content: bytes,
    header_aliases: dict[str, str] | None = None,
) -> list[tuple[int, list[Any]]]:
    suffix = Path(filename).suffix.lower()
    rows: list[tuple[int, list[Any]]] = []
    if suffix == ".xlsx":
        try:
            workbook = load_workbook(
                io.BytesIO(content), read_only=True, data_only=True
            )
        except Exception:
            raise ValueError("无法读取 Excel 文件，请使用下载的 .xlsx 模板") from None
        try:
            sheets = list(workbook.worksheets)
            best_rows: list[tuple[int, list[Any]]] = []
            best_score = 0
            first_rows: list[tuple[int, list[Any]]] = []
            for sheet_index, sheet in enumerate(sheets):
                candidate = [
                    (index, list(row))
                    for index, row in enumerate(sheet.iter_rows(values_only=True), start=1)
                ]
                if sheet_index == 0:
                    first_rows = candidate
                if not header_aliases:
                    continue
                for _, row in candidate:
                    if not any(not _is_blank(cell) for cell in row):
                        continue
                    score = sum(
                        1
                        for cell in row
                        if _normalize_header(cell) in header_aliases
                    )
                    if score > best_score:
                        best_score = score
                        best_rows = candidate
                    break
            if best_score > 0:
                rows = best_rows
            elif sheets:
                rows = first_rows
        finally:
            workbook.close()
        return rows
    if suffix == ".csv":
        text: str | None = None
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("CSV 文件编码无法识别，请使用 UTF-8 或 GBK")
        reader = csv.reader(io.StringIO(text))
        return [(index, row) for index, row in enumerate(reader, start=1)]
    raise ValueError("仅支持 .xlsx 或 .csv 文件，请下载对应操作模板")


def _parse_sheet(
    operation: str, filename: str, content: bytes
) -> tuple[list[tuple[int, dict[str, Any]]], list[str]]:
    aliases = INBOUND_ALIASES if operation == "inbound" else ISSUE_ALIASES
    raw_rows = _read_table(filename, content, aliases)
    header_map: dict[int, str] | None = None
    header_errors: list[str] = []
    data_rows: list[tuple[int, dict[str, Any]]] = []
    for row_number, raw in raw_rows:
        if not any(not _is_blank(cell) for cell in raw):
            continue
        if header_map is None:
            seen: dict[str, int] = {}
            header_map = {}
            for col_index, cell in enumerate(raw):
                key = _normalize_header(cell)
                if not key:
                    continue
                canonical = aliases.get(key)
                if canonical is None:
                    continue
                if canonical in seen:
                    header_errors.append(
                        f"表头第 {col_index + 1} 列与第 {seen[canonical] + 1} 列重复：{_cell_text(cell)}"
                    )
                    continue
                seen[canonical] = col_index
                header_map[col_index] = canonical
            continue
        values: dict[str, Any] = {}
        for col_index, canonical in header_map.items():
            values[canonical] = raw[col_index] if col_index < len(raw) else None
        data_rows.append((row_number, values))
    if header_map is None or not header_map:
        raise ValueError("未找到有效表头，请使用下载的操作模板")
    if header_errors:
        raise ValueError("；".join(header_errors))
    present = set(header_map.values())
    required_headers: list[tuple[set[str], str]] = []
    if operation == "inbound":
        required_headers = [
            ({"material_name", "material_code"}, "物料名称或物料编码"),
            ({"lot_number"}, "批号"),
            ({"package_weight"}, "包装规格"),
            ({"package_count"}, "包装数量"),
            ({"supplier"}, "供应商"),
            ({"expiry_date"}, "有效期"),
        ]
    else:
        required_headers = [
            ({"material_name", "material_code"}, "物料名称或物料编码"),
            ({"requested_weight"}, "需求量"),
        ]
    for keys, label in required_headers:
        if not (present & keys):
            raise ValueError(f"模板缺少必需列：{label}")
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 行，请拆分表格后重试")
    if not data_rows:
        raise ValueError("表格中没有可导入的数据行")
    return data_rows, []


def _validate_inbound_row(
    db: Session,
    row_number: int,
    values: dict[str, Any],
    recorder: User,
) -> ParsedRow:
    errors: list[str] = []
    fields: dict[str, Any] = {}
    material: Material | None = None
    name_text = _cell_text(values.get("material_name"))
    code_text = _cell_text(values.get("material_code"))
    try:
        material = _resolve_material(
            db, name_text, code_text, allow_same_name_group=False
        )
    except ValueError as exc:
        errors.append(str(exc))
    lot_number = _cell_text(values.get("lot_number"))
    if not lot_number:
        errors.append("批号不能为空")
    elif len(lot_number) > 100:
        errors.append("批号不能超过100个字符")
    package_weight: Decimal | None = None
    package_count: int | None = None
    try:
        package_weight = _parse_decimal_value(values.get("package_weight"), "包装规格")
        if package_weight is None or package_weight <= 0:
            errors.append("包装规格必须大于0")
            package_weight = None
    except ValueError as exc:
        errors.append(str(exc))
    try:
        package_count = _parse_int_value(values.get("package_count"), "包装数量")
        if package_count is None or package_count <= 0:
            errors.append("包装数量必须大于0")
            package_count = None
        elif package_count > 100000:
            errors.append("包装数量不能超过100000")
            package_count = None
    except ValueError as exc:
        errors.append(str(exc))
    if (
        material is not None
        and material.material_category == MaterialCategory.PACKAGING
        and package_weight is not None
        and package_weight != package_weight.to_integral_value()
    ):
        errors.append("包材包装规格必须为整数")
    if package_weight is not None and package_count is not None:
        if package_weight * package_count > MAX_QUANTITY:
            errors.append("入库总量超出允许范围")
    supplier = _cell_text(values.get("supplier"))
    if not supplier:
        errors.append("供应商不能为空")
    elif len(supplier) > 128:
        errors.append("供应商不能超过128个字符")
    elif material is not None:
        existing_supplier = db.scalar(
            select(Supplier).where(Supplier.name == supplier)
        )
        if (
            existing_supplier is not None
            and existing_supplier.supplier_category.value != material.material_category.value
        ):
            errors.append("供应商类别（原料/包材）与物料类别不匹配")
    production_date: date | None = None
    expiry_date: date | None = None
    try:
        production_date = _parse_date_value(
            values.get("production_date"), "生产日期"
        )
    except ValueError as exc:
        errors.append(str(exc))
    try:
        expiry_date = _parse_date_value(
            values.get("expiry_date"), "有效期", required=True
        )
        if expiry_date is not None and production_date is not None and expiry_date < production_date:
            errors.append("有效期不能早于生产日期")
    except ValueError as exc:
        errors.append(str(exc))
    received_at: datetime | None = None
    try:
        received_at = _parse_datetime_value(values.get("received_at"), "入库时间")
        if received_at is None:
            received_at = business_now()
    except ValueError as exc:
        errors.append(str(exc))
    operator_text = _cell_text(values.get("operator"))
    operator_fields: dict[str, Any] = {}
    operator_display = ""
    if material is not None and received_at is not None:
        try:
            operator_fields, operator_display = _resolve_operator_fields(
                db, recorder, operator_text, "INBOUND", received_at.date()
            )
        except ValueError as exc:
            errors.append(str(exc))
    remark = _cell_text(values.get("remark")) or None
    if remark and len(remark) > 500:
        errors.append("备注不能超过500个字符")
    fields = {
        "material_id": material.id if material else None,
        "material_code": material.code if material else code_text,
        "material_name": material.name if material else name_text,
        "lot_number": lot_number,
        "package_weight": package_weight,
        "package_count": package_count,
        "supplier": supplier,
        "production_date": production_date,
        "expiry_date": expiry_date,
        "received_at": received_at,
        "operator_text": operator_text,
        "operator_fields": operator_fields,
        "operator_display": operator_display,
        "remark": remark,
    }
    return ParsedRow(row_number=row_number, fields=fields, errors=errors, material=material)


def _validate_issue_row(
    db: Session,
    row_number: int,
    values: dict[str, Any],
    recorder: User,
) -> ParsedRow:
    errors: list[str] = []
    name_text = _cell_text(values.get("material_name"))
    code_text = _cell_text(values.get("material_code"))
    material: Material | None = None
    try:
        material = _resolve_material(
            db, name_text, code_text, allow_same_name_group=True
        )
    except ValueError as exc:
        errors.append(str(exc))
    requested_weight: Decimal | None = None
    try:
        requested_weight = _parse_decimal_value(values.get("requested_weight"), "需求量")
        if requested_weight is None or requested_weight <= 0:
            errors.append("需求量必须大于0")
            requested_weight = None
    except ValueError as exc:
        errors.append(str(exc))
    if (
        material is not None
        and material.material_category == MaterialCategory.PACKAGING
        and requested_weight is not None
        and requested_weight != requested_weight.to_integral_value()
    ):
        errors.append("包材领用数量必须为整数")
    issued_at: datetime | None = None
    try:
        issued_at = _parse_datetime_value(values.get("issued_at"), "领用时间")
        if issued_at is None and material is not None:
            issued_at = _default_issue_datetime(material)
        elif issued_at is None:
            issued_at = business_now()
    except ValueError as exc:
        errors.append(str(exc))
    operator_text = _cell_text(values.get("operator"))
    operator_fields: dict[str, Any] = {}
    operator_display = ""
    if material is not None and issued_at is not None:
        try:
            operator_fields, operator_display = _resolve_operator_fields(
                db,
                recorder,
                operator_text,
                _issue_operation_type(material),
                issued_at.date(),
            )
        except ValueError as exc:
            errors.append(str(exc))
    remark = _cell_text(values.get("remark")) or None
    if remark and len(remark) > 500:
        errors.append("备注不能超过500个字符")
    fields = {
        "material_id": material.id if material else None,
        "material_code": material.code if material else code_text,
        "material_name": material.name if material else name_text,
        "requested_weight": requested_weight,
        "issued_at": issued_at,
        "operator_text": operator_text,
        "operator_fields": operator_fields,
        "operator_display": operator_display,
        "remark": remark,
    }
    return ParsedRow(row_number=row_number, fields=fields, errors=errors, material=material)


def _build_payload(operation: str, fields: dict[str, Any], request_id: str):
    operator_fields = fields.get("operator_fields") or {}
    if operation == "inbound":
        return InboundCreate(
            request_id=request_id,
            material_id=fields["material_id"],
            lot_number=fields["lot_number"],
            supplier=fields["supplier"],
            production_date=fields["production_date"],
            expiry_date=fields["expiry_date"],
            received_at=fields["received_at"],
            remark=fields["remark"],
            package_weight=fields["package_weight"],
            package_count=fields["package_count"],
            **operator_fields,
        )
    return IssueCreate(
        request_id=request_id,
        material_id=fields["material_id"],
        requested_weight=fields["requested_weight"],
        issued_at=fields["issued_at"],
        remark=fields["remark"],
        **operator_fields,
    )


def _validation_error_text(exc: ValidationError) -> str:
    first = exc.errors()[0]
    location = ".".join(str(part) for part in first.get("loc", ()))
    message = str(first.get("msg", "数据格式不正确"))
    return f"{location}：{message}" if location else message


def _preview_data(operation: str, fields: dict[str, Any]) -> dict[str, Any]:
    if operation == "inbound":
        return {
            "material_code": fields.get("material_code") or "",
            "material_name": fields.get("material_name") or "",
            "lot_number": fields.get("lot_number") or "",
            "package_weight": _format_decimal(fields.get("package_weight")),
            "package_count": fields.get("package_count"),
            "supplier": fields.get("supplier") or "",
            "production_date": fields["production_date"].isoformat()
            if fields.get("production_date")
            else "",
            "expiry_date": fields["expiry_date"].isoformat()
            if fields.get("expiry_date")
            else "",
            "received_at": _format_dt(fields.get("received_at")),
            "operator_name": fields.get("operator_display") or "",
            "remark": fields.get("remark") or "",
        }
    return {
        "material_code": fields.get("material_code") or "",
        "material_name": fields.get("material_name") or "",
        "requested_weight": _format_decimal(fields.get("requested_weight")),
        "issued_at": _format_dt(fields.get("issued_at")),
        "operator_name": fields.get("operator_display") or "",
        "remark": fields.get("remark") or "",
    }


def _parse_and_validate_rows(
    db: Session,
    operation: str,
    filename: str,
    content: bytes,
    recorder: User,
) -> list[ParsedRow]:
    data_rows, _ = _parse_sheet(operation, filename, content)
    parser = _validate_inbound_row if operation == "inbound" else _validate_issue_row
    parsed: list[ParsedRow] = []
    for row_number, values in data_rows:
        row = parser(db, row_number, values, recorder)
        if not row.errors and row.material is not None:
            try:
                payload = _build_payload(
                    operation, row.fields, f"VALIDATE-{uuid4().hex}-{row_number}"
                )
                row.fields["_payload_model"] = payload
            except ValidationError as exc:
                row.errors.append(_validation_error_text(exc))
        parsed.append(row)
    return parsed


def preview_bulk_import(
    db: Session,
    operation: str,
    filename: str,
    content: bytes,
    recorder: User,
) -> dict[str, Any]:
    parsed_rows = _parse_and_validate_rows(db, operation, filename, content, recorder)
    for row in parsed_rows:
        row.fields.pop("_payload_model", None)
    results: list[dict[str, Any]] = []
    for row in parsed_rows:
        status_value = "error" if row.errors else "valid"
        results.append(
            {
                "row_number": row.row_number,
                "status": status_value,
                "errors": list(row.errors),
                "data": _preview_data(operation, row.fields),
                "summary": None,
            }
        )
    has_field_errors = any(row.errors for row in parsed_rows)
    if not has_field_errors:
        preview_prefix = f"PREVIEW-{uuid4().hex}"
        for row, result in zip(parsed_rows, results):
            if row.material is None:
                result["status"] = "error"
                continue
            try:
                payload = _build_payload(
                    operation, row.fields, f"{preview_prefix}-{row.row_number}"
                )
                if operation == "inbound":
                    created = create_inbound(db, payload, recorder, commit=False)
                    result["summary"] = (
                        f"批号 {created.lot_number} · "
                        f"{_format_decimal(row.fields['package_weight'])} {created.material.unit}/包 × "
                        f"{row.fields['package_count']} 包 · 供应商 {created.supplier}"
                    )
                else:
                    created = create_issue(db, payload, recorder, commit=False)
                    result["summary"] = (
                        f"预计领取 {created.actual_weight} kg · 应退 {created.expected_return_weight} kg · "
                        f"共 {len(created.packages)} 个包装"
                    )
                    result["data"]["actual_weight"] = format(
                        created.actual_weight, "f"
                    )
                    result["data"]["expected_return_weight"] = format(
                        created.expected_return_weight, "f"
                    )
                    result["data"]["operator_name"] = created.applicant_name
                if operation == "inbound":
                    result["data"]["operator_name"] = created.operator_name
            except HTTPException as exc:
                db.rollback()
                detail = exc.detail
                if not isinstance(detail, str):
                    detail = str(detail)
                result["status"] = "error"
                result["errors"] = [detail]
                for later in results[results.index(result) + 1:]:
                    later["status"] = "unchecked"
                    later["errors"] = ["前序行校验失败，暂未校验"]
                break
            except Exception as exc:  # pragma: no cover - 防御性处理
                db.rollback()
                result["status"] = "error"
                result["errors"] = [str(exc) or "校验失败"]
                for later in results[results.index(result) + 1:]:
                    later["status"] = "unchecked"
                    later["errors"] = ["前序行校验失败，暂未校验"]
                break
        else:
            db.rollback()
    valid_rows = sum(1 for item in results if item["status"] == "valid")
    error_rows = sum(1 for item in results if item["status"] == "error")
    unchecked_rows = sum(1 for item in results if item["status"] == "unchecked")
    return {
        "operation": operation,
        "filename": filename,
        "total_rows": len(results),
        "valid_rows": valid_rows,
        "error_rows": error_rows,
        "unchecked_rows": unchecked_rows,
        "can_commit": bool(results)
        and error_rows == 0
        and unchecked_rows == 0
        and valid_rows == len(results),
        "rows": results,
    }


def _existing_order(
    db: Session, operation: str, request_id: str
) -> tuple[int, str] | None:
    if operation == "inbound":
        row = db.execute(
            select(InboundOrder.id, InboundOrder.order_no).where(
                InboundOrder.request_id == request_id
            )
        ).first()
    else:
        row = db.execute(
            select(IssueOrder.id, IssueOrder.order_no).where(
                IssueOrder.request_id == request_id
            )
        ).first()
    if row is None:
        return None
    return int(row[0]), str(row[1])


def commit_bulk_import(
    db: Session,
    operation: str,
    filename: str,
    content: bytes,
    batch_id: str,
    recorder: User,
) -> dict[str, Any]:
    batch_id = batch_id.strip()
    if not batch_id or len(batch_id) > 50 or not re.fullmatch(r"[A-Za-z0-9._-]+", batch_id):
        raise ValueError("批次标识格式不正确")
    parsed_rows = _parse_and_validate_rows(db, operation, filename, content, recorder)
    for row in parsed_rows:
        if row.errors:
            raise ValueError(f"第 {row.row_number} 行：{'；'.join(row.errors)}")
    results: list[dict[str, Any]] = []
    try:
        for row in parsed_rows:
            request_id = f"BULK-{operation.upper()}-{batch_id}-{row.row_number}"
            existing_order = _existing_order(db, operation, request_id)
            if existing_order is not None:
                results.append(
                    {
                        "row_number": row.row_number,
                        "order_no": existing_order[1],
                        "order_id": existing_order[0],
                        "existing": True,
                    }
                )
                continue
            payload = _build_payload(operation, row.fields, request_id)
            try:
                if operation == "inbound":
                    created = create_inbound(db, payload, recorder, commit=False)
                    results.append(
                        {
                            "row_number": row.row_number,
                            "order_no": created.order_no,
                            "order_id": created.id,
                            "existing": False,
                        }
                    )
                else:
                    created = create_issue(db, payload, recorder, commit=False)
                    results.append(
                        {
                            "row_number": row.row_number,
                            "order_no": created.order_no,
                            "order_id": created.id,
                            "existing": False,
                        }
                    )
            except HTTPException as exc:
                db.rollback()
                detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                raise ValueError(
                    f"第 {row.row_number} 行：{detail}（本批次已全部回滚，未入账）"
                ) from None
            except ValidationError as exc:
                db.rollback()
                raise ValueError(
                    f"第 {row.row_number} 行：{_validation_error_text(exc)}（本批次已全部回滚，未入账）"
                ) from None
        db.commit()
    except ValueError:
        raise
    except Exception:
        db.rollback()
        raise
    return {
        "operation": operation,
        "total_rows": len(results),
        "rows": results,
    }


def build_import_template(operation: str) -> tuple[bytes, str]:
    if operation not in OPERATION_LABELS:
        raise ValueError("不支持的导入操作")
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "入库数据" if operation == "inbound" else "领用数据"
    headers = INBOUND_HEADERS if operation == "inbound" else ISSUE_HEADERS
    header_fill = PatternFill("solid", fgColor="0F5C55")
    header_font = Font(color="FFFFFF", bold=True)
    for col_index, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col_index, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        width = 16 if len(header) <= 4 else 20
        sheet.column_dimensions[get_column_letter(col_index)].width = width
    sheet.freeze_panes = "A2"
    if operation == "inbound":
        sheet.column_dimensions["A"].width = 18
        sheet.column_dimensions["B"].width = 16
        sheet.column_dimensions["C"].width = 18
        sheet.column_dimensions["F"].width = 22
        sheet.column_dimensions["I"].width = 22
        notes = [
            ["字段", "是否必填", "填写说明"],
            ["物料名称 / 物料编码", "至少填一项", "填写启用物料名称；同名多编码时必须填写物料编码"],
            ["批号", "必填", "原料/包材批号，最多 100 字"],
            ["包装规格", "必填", "原料可填最多三位小数；包材必须为整数；单位按物料自动识别（kg/包 或 pc/包）"],
            ["包装数量", "必填", "大于 0 的整数（包）"],
            ["供应商", "必填", "可填启用的供应商名称，也可手填新供应商；如供应商已存在，类别须与物料一致"],
            ["生产日期", "选填", "格式 YYYY-MM-DD"],
            ["有效期", "必填", "格式 YYYY-MM-DD，不得早于生产日期"],
            ["入库时间", "选填", "格式 YYYY-MM-DD HH:mm:ss，不填默认导入当前时间，不得晚于当前时间"],
            ["操作人", "选填", "可填员工姓名、工号或外来人员姓名；不填按默认操作人规则自动解析"],
            ["备注", "选填", "最多 500 字"],
            [],
            ["示例", "包装规格", "包装数量", "批号", "供应商", "有效期", "入库时间"],
            ["", "25", "10", "LOT-001", "示例供应商", "2027-12-31", "2026-12-22 09:00:00"],
        ]
    else:
        sheet.column_dimensions["A"].width = 20
        sheet.column_dimensions["B"].width = 18
        sheet.column_dimensions["D"].width = 22
        notes = [
            ["字段", "是否必填", "填写说明"],
            ["物料名称 / 物料编码", "至少填一项", "按名称统一领用；同名不同编码自动选包；如填写编码须为启用物料"],
            ["需求量", "必填", "原料可填最多三位小数；包材必须为整数；单位按物料自动识别（kg 或 pc）"],
            ["领用时间", "选填", "格式 YYYY-MM-DD HH:mm:ss，不填按物料类别带出默认领用时间，不得晚于当前时间"],
            ["领用操作人", "选填", "可填员工姓名、工号或外来人员姓名；不填按对应领料类别默认操作人规则自动解析"],
            ["备注", "选填", "最多 500 字"],
            [],
            ["示例", "需求量", "领用时间", "领用操作人"],
            ["示例原料", "10", "2026-12-22 17:00:00", "张三"],
        ]
    guide = workbook.create_sheet("填写说明")
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 14
    guide.column_dimensions["C"].width = 72
    for row_index, row_values in enumerate(notes, start=1):
        for col_index, value in enumerate(row_values, start=1):
            cell = guide.cell(row=row_index, column=col_index, value=value)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if row_index == 1:
                cell.font = Font(bold=True)
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    label = OPERATION_LABELS[operation]
    return output.getvalue(), f"{label}批量导入模板.xlsx"
