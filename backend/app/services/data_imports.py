from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employee import OPERATION_TYPES, Employee, EmployeeOperation
from app.models.enums import MaterialCategory, MaterialType, PackagingKind, SupplierCategory
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.supplier import Supplier
from app.models.transaction import InboundOrder, SampleRecord
from app.models.user import User
from app.schemas.inventory import SampleCreate
from app.services.bulk_imports import (
    MAX_IMPORT_ROWS,
    _cell_text,
    _format_decimal,
    _format_dt,
    _is_blank,
    _normalize_header,
    _parse_date_value,
    _parse_datetime_value,
    _parse_decimal_value,
    _parse_int_value,
    _read_table,
    _resolve_operator_fields,
    _validation_error_text,
)
from app.services.inbounds import sample_inbound
from app.services.operators import business_today

DATA_OPERATION_LABELS = {
    "material": "原料资料",
    "supplier": "供应商",
    "employee": "员工",
}


@dataclass
class DataRow:
    row_number: int
    fields: dict[str, Any]
    errors: list[str]


def _alias_map(values: dict[str, str]) -> dict[str, str]:
    return {_normalize_header(key): value for key, value in values.items()}


HEADERS: dict[str, list[str]] = {
    "material": [
        "物料编码",
        "物料名称",
        "物料类别",
        "包材分类",
        "计量单位",
        "默认供应商",
        "启停状态",
    ],
    "supplier": [
        "供应商名称",
        "供应商类别",
        "地址",
        "联系方式",
        "备注",
        "启停状态",
    ],
    "employee": [
        "姓名",
        "工号",
        "职位",
        "入职日期",
        "离职日期",
        "负责操作",
        "备注",
    ],
    "sample": [
        "入库单号",
        "物料编码",
        "物料名称",
        "批号",
        "取样包装编号",
        "取样数量",
        "取样时间",
        "取样操作人",
        "备注",
    ],
}

ALIASES: dict[str, dict[str, str]] = {
    "material": _alias_map(
        {
            "物料编码": "code",
            "原料编码": "code",
            "编码": "code",
            "物料名称": "name",
            "原料名称": "name",
            "名称": "name",
            "物料类别": "material_category",
            "类别": "material_category",
            "包材分类": "packaging_kind",
            "包材类型": "packaging_kind",
            "内包材/外包材": "packaging_kind",
            "计量单位": "unit",
            "单位": "unit",
            "默认供应商": "supplier",
            "供应商": "supplier",
            "启停状态": "is_active",
            "状态": "is_active",
            "是否启用": "is_active",
        }
    ),
    "supplier": _alias_map(
        {
            "供应商名称": "name",
            "名称": "name",
            "供应商类别": "supplier_category",
            "类别": "supplier_category",
            "地址": "address",
            "联系方式": "contact",
            "联系人": "contact",
            "联系电话": "contact",
            "备注": "remark",
            "启停状态": "is_active",
            "状态": "is_active",
            "是否启用": "is_active",
        }
    ),
    "employee": _alias_map(
        {
            "姓名": "name",
            "员工姓名": "name",
            "工号": "employee_no",
            "员工工号": "employee_no",
            "职位": "position",
            "岗位": "position",
            "职位/岗位": "position",
            "入职日期": "hire_date",
            "离职日期": "leave_date",
            "负责操作": "responsible_operations",
            "负责操作类型": "responsible_operations",
            "备注": "remark",
        }
    ),
    "sample": _alias_map(
        {
            "入库单号": "inbound_order_no",
            "入库单编号": "inbound_order_no",
            "物料编码": "material_code",
            "原料编码": "material_code",
            "编码": "material_code",
            "物料名称": "material_name",
            "原料名称": "material_name",
            "名称": "material_name",
            "批号": "lot_number",
            "原料批号": "lot_number",
            "包材批号": "lot_number",
            "原料/包材批号": "lot_number",
            "取样包装编号": "package_no",
            "包装编号": "package_no",
            "取样包装": "package_no",
            "取样数量": "sample_weight",
            "取样量": "sample_weight",
            "取样时间": "sampled_at",
            "业务时间": "sampled_at",
            "取样操作人": "operator",
            "操作人": "operator",
            "备注": "remark",
        }
    ),
}

REQUIRED_HEADERS: dict[str, list[tuple[set[str], str]]] = {
    "material": [
        ({"code"}, "物料编码"),
        ({"name"}, "物料名称"),
        ({"material_category"}, "物料类别"),
    ],
    "supplier": [
        ({"name"}, "供应商名称"),
        ({"supplier_category"}, "供应商类别"),
    ],
    "employee": [
        ({"name"}, "姓名"),
        ({"hire_date"}, "入职日期"),
    ],
    "sample": [
        ({"inbound_order_no", "material_name", "material_code"}, "入库单号或物料名称/编码"),
    ],
}

SHEET_TITLES = {
    "material": "原料资料数据",
    "supplier": "供应商数据",
    "employee": "员工数据",
    "sample": "取样数据",
}

OPERATION_LABELS = {
    "INBOUND": "入库",
    "SAMPLE": "取样",
    "ISSUE_RAW": "原料领料",
    "ISSUE_INNER": "内包材领料",
    "ISSUE_OUTER": "外包材领料",
    "RETURN": "退料",
    "EXPIRE": "过期处理",
    "INITIAL_STOCK": "期初初始化",
}

OPERATION_TOKEN_ALIASES = {
    "入库": "INBOUND",
    "INBOUND": "INBOUND",
    "取样": "SAMPLE",
    "取样登记": "SAMPLE",
    "SAMPLE": "SAMPLE",
    "原料领料": "ISSUE_RAW",
    "原料领用": "ISSUE_RAW",
    "原料领料员": "ISSUE_RAW",
    "ISSUE_RAW": "ISSUE_RAW",
    "内包材领料": "ISSUE_INNER",
    "内包材领用": "ISSUE_INNER",
    "ISSUE_INNER": "ISSUE_INNER",
    "外包材领料": "ISSUE_OUTER",
    "外包材领用": "ISSUE_OUTER",
    "ISSUE_OUTER": "ISSUE_OUTER",
    "退料": "RETURN",
    "退料登记": "RETURN",
    "RETURN": "RETURN",
    "过期": "EXPIRE",
    "过期处理": "EXPIRE",
    "EXPIRE": "EXPIRE",
    "期初": "INITIAL_STOCK",
    "期初初始化": "INITIAL_STOCK",
    "期初库存": "INITIAL_STOCK",
    "INITIAL_STOCK": "INITIAL_STOCK",
}


def _parse_bool_value(value: Any, label: str, default: bool = True) -> bool:
    if _is_blank(value):
        return default
    text = _cell_text(value).strip().lower()
    if text in {"启用", "是", "true", "1", "yes", "正常"}:
        return True
    if text in {"停用", "否", "false", "0", "no", "禁用"}:
        return False
    raise ValueError(f"{label}应填写“启用”或“停用”")


def _parse_material_category(value: Any) -> MaterialCategory:
    text = _cell_text(value).strip()
    if not text:
        raise ValueError("物料类别不能为空（填写 原料 或 包材）")
    key = text.lower()
    if key in {"原料", "raw"}:
        return MaterialCategory.RAW
    if key in {"包材", "packaging"}:
        return MaterialCategory.PACKAGING
    raise ValueError("物料类别只能填写“原料”或“包材”")


def _parse_packaging_kind(value: Any) -> PackagingKind:
    text = _cell_text(value).strip()
    if not text:
        raise ValueError("包材必须填写包材分类（内包材 或 外包材）")
    key = text.lower()
    if key in {"内包材", "inner", "内包装", "内"}:
        return PackagingKind.INNER
    if key in {"外包材", "outer", "外包装", "外"}:
        return PackagingKind.OUTER
    raise ValueError("包材分类只能填写“内包材”或“外包材”")


def _parse_supplier_category(value: Any) -> SupplierCategory:
    text = _cell_text(value).strip()
    if not text:
        raise ValueError("供应商类别不能为空（填写 原料 或 包材）")
    key = text.lower()
    if key in {"原料", "raw"}:
        return SupplierCategory.RAW
    if key in {"包材", "packaging"}:
        return SupplierCategory.PACKAGING
    raise ValueError("供应商类别只能填写“原料”或“包材”")


def _parse_operations(value: Any) -> list[str]:
    text = _cell_text(value).strip()
    if not text:
        return []
    tokens = [item for item in re.split(r"[、,，;；/|\s]+", text) if item]
    result: set[str] = set()
    for token in tokens:
        raw = token.strip()
        code = OPERATION_TOKEN_ALIASES.get(raw) or OPERATION_TOKEN_ALIASES.get(raw.upper())
        if code is None:
            raise ValueError(f"不支持的操作类型：{raw}")
        result.add(code)
    return [code for code in OPERATION_TYPES if code in result]


def _parse_operation_sheet(
    operation: str, filename: str, content: bytes
) -> list[tuple[int, dict[str, Any]]]:
    aliases = ALIASES[operation]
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
    for keys, label in REQUIRED_HEADERS[operation]:
        if not (present & keys):
            raise ValueError(f"模板缺少必需列：{label}")
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise ValueError(f"单次最多导入 {MAX_IMPORT_ROWS} 行，请拆分表格后重试")
    if not data_rows:
        raise ValueError("表格中没有可导入的数据行")
    return data_rows


def _parse_material_row(
    db: Session, row_number: int, values: dict[str, Any], recorder: User
) -> DataRow:
    errors: list[str] = []
    raw_code = _cell_text(values.get("code")).strip()
    code = raw_code.upper()
    if not code:
        errors.append("物料编码不能为空")
    elif len(code) > 64:
        errors.append("物料编码不能超过64个字符")
    name = _cell_text(values.get("name")).strip()
    if not name:
        errors.append("物料名称不能为空")
    elif len(name) > 128:
        errors.append("物料名称不能超过128个字符")
    category: MaterialCategory | None = None
    try:
        category = _parse_material_category(values.get("material_category"))
    except ValueError as exc:
        errors.append(str(exc))
    kind: PackagingKind | None = None
    kind_text = _cell_text(values.get("packaging_kind")).strip()
    if category == MaterialCategory.PACKAGING:
        try:
            kind = _parse_packaging_kind(values.get("packaging_kind"))
        except ValueError as exc:
            errors.append(str(exc))
    elif category == MaterialCategory.RAW and kind_text:
        errors.append("原料不需要填写包材分类")
    unit = "pc"
    if category != MaterialCategory.PACKAGING:
        unit = _cell_text(values.get("unit")).strip().lower() or "kg"
        if len(unit) > 16:
            errors.append("计量单位不能超过16个字符")
    supplier = _cell_text(values.get("supplier")).strip() or None
    if supplier and len(supplier) > 128:
        errors.append("默认供应商不能超过128个字符")
    is_active = True
    try:
        is_active = _parse_bool_value(values.get("is_active"), "启停状态", True)
    except ValueError as exc:
        errors.append(str(exc))
    if code and len(code) <= 64:
        existing = db.scalar(
            select(Material.id).where(func.upper(Material.code) == code)
        )
        if existing is not None:
            errors.append(f"物料编码已存在：{code}")
    if supplier and len(supplier) <= 128 and category is not None:
        existing_supplier = db.scalar(
            select(Supplier).where(Supplier.name == supplier)
        )
        if (
            existing_supplier is not None
            and existing_supplier.supplier_category.value != category.value
        ):
            errors.append("供应商类别（原料/包材）与物料类别不匹配")
    fields = {
        "code": code,
        "name": name,
        "material_category": category,
        "packaging_kind": kind,
        "unit": unit,
        "supplier": supplier,
        "is_active": is_active,
    }
    return DataRow(row_number=row_number, fields=fields, errors=errors)


def _parse_supplier_row(
    db: Session, row_number: int, values: dict[str, Any], recorder: User
) -> DataRow:
    errors: list[str] = []
    name = _cell_text(values.get("name")).strip()
    if not name:
        errors.append("供应商名称不能为空")
    elif len(name) > 128:
        errors.append("供应商名称不能超过128个字符")
    category: SupplierCategory | None = None
    try:
        category = _parse_supplier_category(values.get("supplier_category"))
    except ValueError as exc:
        errors.append(str(exc))
    address = _cell_text(values.get("address")).strip() or None
    if address and len(address) > 255:
        errors.append("地址不能超过255个字符")
    contact = _cell_text(values.get("contact")).strip() or None
    if contact and len(contact) > 128:
        errors.append("联系方式不能超过128个字符")
    remark = _cell_text(values.get("remark")).strip() or None
    if remark and len(remark) > 500:
        errors.append("备注不能超过500个字符")
    is_active = True
    try:
        is_active = _parse_bool_value(values.get("is_active"), "启停状态", True)
    except ValueError as exc:
        errors.append(str(exc))
    if name and len(name) <= 128:
        existing = db.scalar(select(Supplier.id).where(Supplier.name == name))
        if existing is not None:
            errors.append(f"供应商名称已存在：{name}")
    fields = {
        "name": name,
        "supplier_category": category,
        "address": address,
        "contact": contact,
        "remark": remark,
        "is_active": is_active,
    }
    return DataRow(row_number=row_number, fields=fields, errors=errors)


def _parse_employee_row(
    db: Session, row_number: int, values: dict[str, Any], recorder: User
) -> DataRow:
    errors: list[str] = []
    name = _cell_text(values.get("name")).strip()
    if not name:
        errors.append("姓名不能为空")
    elif len(name) > 100:
        errors.append("姓名不能超过100个字符")
    employee_no = _cell_text(values.get("employee_no")).strip() or None
    if employee_no and len(employee_no) > 50:
        errors.append("工号不能超过50个字符")
    position = _cell_text(values.get("position")).strip() or None
    if position and len(position) > 100:
        errors.append("职位不能超过100个字符")
    hire_date: date | None = None
    leave_date: date | None = None
    try:
        hire_date = _parse_date_value(values.get("hire_date"), "入职日期", required=True)
    except ValueError as exc:
        errors.append(str(exc))
    try:
        leave_date = _parse_date_value(values.get("leave_date"), "离职日期")
        if leave_date is not None and hire_date is not None and leave_date < hire_date:
            errors.append("离职日期不能早于入职日期")
    except ValueError as exc:
        errors.append(str(exc))
    operations: list[str] = []
    try:
        operations = _parse_operations(values.get("responsible_operations"))
    except ValueError as exc:
        errors.append(str(exc))
    remark = _cell_text(values.get("remark")).strip() or None
    if remark and len(remark) > 500:
        errors.append("备注不能超过500个字符")
    if employee_no and len(employee_no) <= 50:
        existing = db.scalar(
            select(Employee.id).where(Employee.employee_no == employee_no)
        )
        if existing is not None:
            errors.append(f"员工工号已存在：{employee_no}")
    fields = {
        "name": name,
        "employee_no": employee_no,
        "position": position,
        "hire_date": hire_date,
        "leave_date": leave_date,
        "responsible_operations": operations,
        "remark": remark,
    }
    return DataRow(row_number=row_number, fields=fields, errors=errors)


def _parse_sample_row(
    db: Session, row_number: int, values: dict[str, Any], recorder: User
) -> DataRow:
    errors: list[str] = []
    order_no = _cell_text(values.get("inbound_order_no")).strip()
    name_text = _cell_text(values.get("material_name")).strip()
    code_text = _cell_text(values.get("material_code")).strip().upper()
    lot_number = _cell_text(values.get("lot_number")).strip()
    lot: InventoryLot | None = None
    inbound_order: InboundOrder | None = None
    if order_no:
        inbound_order = db.scalar(
            select(InboundOrder).where(func.upper(InboundOrder.order_no) == order_no.upper())
        )
        if inbound_order is None:
            errors.append(f"入库单号不存在：{order_no}")
        else:
            lot = db.scalar(
                select(InventoryLot).where(
                    InventoryLot.inbound_order_id == inbound_order.id
                )
            )
            if lot is None:
                errors.append("入库单缺少批次信息")
            else:
                if code_text and lot.material.code.upper() != code_text:
                    errors.append("入库单号与物料编码不匹配")
                if name_text and lot.material.name.strip().lower() != name_text.lower():
                    errors.append("入库单号与物料名称不匹配")
                if lot_number and lot.lot_number.strip() != lot_number:
                    errors.append("入库单号与批号不匹配")
                if not lot_number:
                    lot_number = lot.lot_number
                if not code_text:
                    code_text = lot.material.code
                if not name_text:
                    name_text = lot.material.name
    else:
        if not ((name_text or code_text) and lot_number):
            errors.append("请填写入库单号，或同时填写物料名称/编码和批号")
        else:
            materials: list[Material] = []
            if code_text:
                material = db.scalar(
                    select(Material).where(func.upper(Material.code) == code_text)
                )
                if material is None:
                    errors.append(f"物料编码不存在：{code_text}")
                else:
                    if name_text and material.name.strip().lower() != name_text.lower():
                        errors.append("物料编码与物料名称不匹配")
                    materials = [material]
            else:
                materials = list(
                    db.scalars(
                        select(Material)
                        .where(func.lower(func.trim(Material.name)) == name_text.lower())
                        .order_by(Material.id)
                    ).all()
                )
                if not materials:
                    errors.append(f"物料名称不存在：{name_text}")
            if materials:
                material_ids = [item.id for item in materials]
                candidates = list(
                    db.scalars(
                        select(InventoryLot)
                        .join(InboundOrder, InventoryLot.inbound_order_id == InboundOrder.id)
                        .where(
                            InventoryLot.material_id.in_(material_ids),
                            InventoryLot.lot_number == lot_number,
                            InventoryLot.inbound_order_id.is_not(None),
                        )
                        .order_by(InventoryLot.id)
                    ).all()
                )
                if not candidates:
                    errors.append("未找到待取样批次（可能已取样或入库单不存在）")
                elif len(candidates) > 1:
                    errors.append("匹配到多个批次，请填写入库单号")
                else:
                    lot = candidates[0]
                    inbound_order = db.get(InboundOrder, lot.inbound_order_id)
    package_no = 1
    try:
        parsed_package_no = _parse_int_value(values.get("package_no"), "取样包装编号")
        if parsed_package_no is not None:
            if parsed_package_no <= 0:
                errors.append("取样包装编号必须为正整数")
            else:
                package_no = parsed_package_no
    except ValueError as exc:
        errors.append(str(exc))
    package: InventoryPackage | None = None
    if lot is not None:
        packages = list(
            db.scalars(
                select(InventoryPackage)
                .where(InventoryPackage.lot_id == lot.id)
                .order_by(InventoryPackage.package_no)
            ).all()
        )
        package = next((item for item in packages if item.package_no == package_no), None)
        if package is None and package_no > 0:
            errors.append(f"包装编号 {package_no} 不存在（该批次共 {len(packages)} 包）")
    sample_weight: Decimal | None = None
    try:
        sample_weight = _parse_decimal_value(values.get("sample_weight"), "取样数量")
        if sample_weight is not None and sample_weight <= 0:
            errors.append("取样数量必须大于0")
            sample_weight = None
    except ValueError as exc:
        errors.append(str(exc))
    if (
        lot is not None
        and sample_weight is not None
        and lot.material.material_category == MaterialCategory.PACKAGING
        and sample_weight != sample_weight.to_integral_value()
    ):
        errors.append("包材取样数量必须为整数")
    sampled_at: datetime | None = None
    try:
        sampled_at = _parse_datetime_value(values.get("sampled_at"), "取样时间")
    except ValueError as exc:
        errors.append(str(exc))
    operator_text = _cell_text(values.get("operator")).strip()
    operator_fields: dict[str, Any] = {}
    operator_display = ""
    if lot is not None:
        on_date = sampled_at.date() if sampled_at is not None else business_today()
        try:
            operator_fields, operator_display = _resolve_operator_fields(
                db, recorder, operator_text, "SAMPLE", on_date
            )
        except ValueError as exc:
            errors.append(str(exc))
    remark = _cell_text(values.get("remark")).strip() or None
    if remark and len(remark) > 500:
        errors.append("备注不能超过500个字符")
    material = lot.material if lot is not None else None
    is_packaging = (
        material is not None and material.material_category == MaterialCategory.PACKAGING
    )
    unit = "pc" if is_packaging else ((material.unit if material is not None else None) or "kg")
    fields = {
        "inbound_id": inbound_order.id if inbound_order is not None and lot is not None else None,
        "inbound_order_no": inbound_order.order_no if inbound_order is not None else order_no,
        "material_id": material.id if material is not None else None,
        "material_code": material.code if material is not None else code_text,
        "material_name": material.name if material is not None else name_text,
        "lot_id": lot.id if lot is not None else None,
        "lot_number": lot.lot_number if lot is not None else lot_number,
        "package_id": package.id if package is not None else None,
        "package_no": package.package_no if package is not None else package_no,
        "is_packaging": is_packaging,
        "unit": unit,
        "sample_weight": sample_weight,
        "sampled_at": sampled_at,
        "operator_text": operator_text,
        "operator_fields": operator_fields,
        "operator_display": operator_display,
        "remark": remark,
    }
    return DataRow(row_number=row_number, fields=fields, errors=errors)


ROW_PARSERS = {
    "material": _parse_material_row,
    "supplier": _parse_supplier_row,
    "employee": _parse_employee_row,
    "sample": _parse_sample_row,
}


def _mark_duplicates(operation: str, rows: list[DataRow]) -> None:
    key_fn = {
        "material": lambda row: row.fields.get("code") or None,
        "supplier": lambda row: row.fields.get("name") or None,
        "employee": lambda row: row.fields.get("employee_no") or None,
        "sample": lambda row: row.fields.get("lot_id") or None,
    }[operation]
    label = {
        "material": "物料编码",
        "supplier": "供应商名称",
        "employee": "工号",
        "sample": "同一入库单",
    }[operation]
    groups: dict[Any, list[DataRow]] = {}
    for row in rows:
        key = key_fn(row)
        if key is not None:
            groups.setdefault(key, []).append(row)
    for key, group in groups.items():
        if len(group) <= 1:
            continue
        for row in group:
            row.errors.append(f"{label}在表格中重复：{key}")


def _parse_and_validate_rows(
    db: Session,
    operation: str,
    filename: str,
    content: bytes,
    recorder: User,
) -> list[DataRow]:
    data_rows = _parse_operation_sheet(operation, filename, content)
    parser = ROW_PARSERS[operation]
    parsed = [
        parser(db, row_number, values, recorder)
        for row_number, values in data_rows
    ]
    _mark_duplicates(operation, parsed)
    return parsed


def _preview_data(operation: str, fields: dict[str, Any]) -> dict[str, Any]:
    if operation == "material":
        category = fields.get("material_category")
        kind = fields.get("packaging_kind")
        return {
            "name": fields.get("name") or "",
            "code": fields.get("code") or "",
            "category_label": {
                MaterialCategory.RAW: "原料",
                MaterialCategory.PACKAGING: "包材",
            }.get(category, ""),
            "packaging_kind_label": {
                PackagingKind.INNER: "内包材",
                PackagingKind.OUTER: "外包材",
            }.get(kind, ""),
            "unit": fields.get("unit") or "",
            "supplier": fields.get("supplier") or "",
            "status_label": "启用" if fields.get("is_active", True) else "停用",
        }
    if operation == "supplier":
        category = fields.get("supplier_category")
        return {
            "name": fields.get("name") or "",
            "category_label": {
                SupplierCategory.RAW: "原料",
                SupplierCategory.PACKAGING: "包材",
            }.get(category, ""),
            "address": fields.get("address") or "",
            "contact": fields.get("contact") or "",
            "remark": fields.get("remark") or "",
            "status_label": "启用" if fields.get("is_active", True) else "停用",
        }
    if operation == "employee":
        operations = fields.get("responsible_operations") or []
        hire_date = fields.get("hire_date")
        leave_date = fields.get("leave_date")
        return {
            "name": fields.get("name") or "",
            "employee_no": fields.get("employee_no") or "",
            "position": fields.get("position") or "",
            "hire_date": hire_date.isoformat() if hire_date else "",
            "leave_date": leave_date.isoformat() if leave_date else "",
            "operations_label": "、".join(
                OPERATION_LABELS.get(item, item) for item in operations
            ),
            "remark": fields.get("remark") or "",
        }
    sampled_at = fields.get("sampled_at")
    sample_weight = fields.get("sample_weight")
    return {
        "inbound_order_no": fields.get("inbound_order_no") or "",
        "material_name": fields.get("material_name") or "",
        "material_code": fields.get("material_code") or "",
        "lot_number": fields.get("lot_number") or "",
        "package_no": fields.get("package_no") or 1,
        "sample_weight_text": _format_decimal(sample_weight)
        if sample_weight is not None
        else "",
        "unit": fields.get("unit") or "",
        "sampled_at": _format_dt(sampled_at) if sampled_at else "",
        "operator_name": fields.get("operator_display") or "",
        "remark": fields.get("remark") or "",
    }


def _preview_summary(operation: str, data: dict[str, Any]) -> str | None:
    if operation == "material":
        parts = [data.get("category_label") or "未分类", f"单位 {data.get('unit') or '—'}", data.get("status_label") or ""]
        if data.get("supplier"):
            parts.append(f"默认供应商 {data['supplier']}")
        return " · ".join(item for item in parts if item)
    if operation == "supplier":
        return f"{data.get('category_label') or '未分类'} · {data.get('status_label') or ''}"
    if operation == "employee":
        ops = data.get("operations_label") or "未设置"
        return f"入职 {data.get('hire_date') or '—'} · 负责操作 {ops}"
    return None


def _build_sample_payload(fields: dict[str, Any], request_id: str) -> SampleCreate:
    return SampleCreate(
        request_id=request_id,
        package_id=fields["package_id"],
        sample_weight=fields.get("sample_weight"),
        sampled_at=fields.get("sampled_at"),
        remark=fields.get("remark"),
        **(fields.get("operator_fields") or {}),
    )


def preview_data_import(
    db: Session,
    operation: str,
    filename: str,
    content: bytes,
    recorder: User,
) -> dict[str, Any]:
    parsed_rows = _parse_and_validate_rows(db, operation, filename, content, recorder)
    results: list[dict[str, Any]] = []
    for row in parsed_rows:
        result = {
            "row_number": row.row_number,
            "status": "error" if row.errors else "valid",
            "errors": list(row.errors),
            "data": _preview_data(operation, row.fields),
            "summary": None
            if row.errors
            else _preview_summary(operation, _preview_data(operation, row.fields)),
        }
        results.append(result)
    has_field_errors = any(row.errors for row in parsed_rows)
    if operation == "sample" and not has_field_errors:
        preview_prefix = f"PREVIEW-{uuid4().hex}"
        for row, result in zip(parsed_rows, results):
            if row.fields.get("inbound_id") is None or row.fields.get("package_id") is None:
                result["status"] = "error"
                result["errors"] = ["缺少入库单或包装信息"]
                for later in results[results.index(result) + 1:]:
                    later["status"] = "unchecked"
                    later["errors"] = ["前序行校验失败，暂未校验"]
                break
            try:
                payload = _build_sample_payload(
                    row.fields, f"{preview_prefix}-{row.row_number}"
                )
                created = sample_inbound(
                    db, row.fields["inbound_id"], payload, recorder, commit=False
                )
                sample = created.sample
                if sample is not None:
                    row.fields["sample_weight"] = sample.sample_weight
                    row.fields["sampled_at"] = sample.sampled_at
                    row.fields["operator_display"] = sample.operator_name
                    result["data"] = _preview_data(operation, row.fields)
                    result["summary"] = (
                        f"批号 {row.fields.get('lot_number') or '—'} · "
                        f"第 {row.fields.get('package_no') or 1} 包 · "
                        f"取样量 {_format_decimal(sample.sample_weight)} {row.fields.get('unit') or ''} · "
                        f"取样时间 {_format_dt(sample.sampled_at)} · 操作人 {sample.operator_name}"
                    )
            except HTTPException as exc:
                db.rollback()
                detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                result["status"] = "error"
                result["errors"] = [detail]
                for later in results[results.index(result) + 1:]:
                    later["status"] = "unchecked"
                    later["errors"] = ["前序行校验失败，暂未校验"]
                break
            except Exception as exc:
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


def commit_data_import(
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
    current_row: DataRow | None = None
    try:
        for row in parsed_rows:
            current_row = row
            fields = row.fields
            if operation == "material":
                material = Material(
                    code=fields["code"],
                    name=fields["name"],
                    material_category=fields["material_category"],
                    packaging_kind=fields["packaging_kind"],
                    supplier=fields.get("supplier"),
                    unit=fields["unit"],
                    is_active=fields.get("is_active", True),
                    material_type=MaterialType.FULL_PACKAGE,
                )
                db.add(material)
                db.flush()
                results.append(
                    {
                        "row_number": row.row_number,
                        "order_no": material.code,
                        "order_id": material.id,
                        "existing": False,
                    }
                )
            elif operation == "supplier":
                supplier = Supplier(
                    name=fields["name"],
                    supplier_category=fields["supplier_category"],
                    address=fields.get("address"),
                    contact=fields.get("contact"),
                    remark=fields.get("remark"),
                    is_active=fields.get("is_active", True),
                )
                db.add(supplier)
                db.flush()
                results.append(
                    {
                        "row_number": row.row_number,
                        "order_no": supplier.name,
                        "order_id": supplier.id,
                        "existing": False,
                    }
                )
            elif operation == "employee":
                employee = Employee(
                    name=fields["name"],
                    employee_no=fields.get("employee_no"),
                    position=fields.get("position"),
                    hire_date=fields["hire_date"],
                    leave_date=fields.get("leave_date"),
                    remark=fields.get("remark"),
                )
                employee.operations = [
                    EmployeeOperation(operation_type=operation_type)
                    for operation_type in fields.get("responsible_operations") or []
                ]
                db.add(employee)
                db.flush()
                results.append(
                    {
                        "row_number": row.row_number,
                        "order_no": employee.employee_no or employee.name,
                        "order_id": employee.id,
                        "existing": False,
                    }
                )
            else:
                request_id = f"BULK-SAMPLE-{batch_id}-{row.row_number}"
                existing_sample = db.scalar(
                    select(SampleRecord.id).where(SampleRecord.request_id == request_id)
                )
                payload = _build_sample_payload(fields, request_id)
                created = sample_inbound(
                    db, fields["inbound_id"], payload, recorder, commit=False
                )
                results.append(
                    {
                        "row_number": row.row_number,
                        "order_no": created.order_no,
                        "order_id": created.id,
                        "existing": existing_sample is not None,
                    }
                )
        db.commit()
    except HTTPException as exc:
        db.rollback()
        detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        row_no = current_row.row_number if current_row is not None else 0
        raise ValueError(
            f"第 {row_no} 行：{detail}（本批次已全部回滚，未入账）"
        ) from None
    except ValidationError as exc:
        db.rollback()
        row_no = current_row.row_number if current_row is not None else 0
        raise ValueError(
            f"第 {row_no} 行：{_validation_error_text(exc)}（本批次已全部回滚，未入账）"
        ) from None
    except IntegrityError:
        db.rollback()
        row_no = current_row.row_number if current_row is not None else 0
        raise ValueError(
            f"第 {row_no} 行：保存失败（编码、工号或名称可能已存在）（本批次已全部回滚，未入账）"
        ) from None
    except ValueError:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return {
        "operation": operation,
        "total_rows": len(results),
        "rows": results,
    }


TEMPLATE_GUIDES: dict[str, list[list[str]]] = {
    "material": [
        ["字段", "是否必填", "填写说明"],
        ["物料编码", "必填", "唯一，最多 64 字符，自动转为大写"],
        ["物料名称", "必填", "最多 128 字符；允许同名不同编码"],
        ["物料类别", "必填", "填写 原料 或 包材"],
        ["包材分类", "包材必填", "填写 内包材 或 外包材；原料留空"],
        ["计量单位", "选填", "原料默认 kg，可填 g 等；包材固定为 pc（无需填写）"],
        ["默认供应商", "选填", "可填已有供应商名称或手填；如已存在供应商，类别须与物料类别一致"],
        ["启停状态", "选填", "填写 启用 或 停用，默认启用"],
        [],
        ["示例", "物料编码", "物料名称", "物料类别", "包材分类", "计量单位", "默认供应商", "启停状态"],
        ["", "MAT-001", "示例原料", "原料", "", "kg", "示例供应商", "启用"],
    ],
    "supplier": [
        ["字段", "是否必填", "填写说明"],
        ["供应商名称", "必填", "唯一，最多 128 字符"],
        ["供应商类别", "必填", "填写 原料 或 包材"],
        ["地址", "选填", "最多 255 字符"],
        ["联系方式", "选填", "最多 128 字符"],
        ["备注", "选填", "最多 500 字符"],
        ["启停状态", "选填", "填写 启用 或 停用，默认启用；营业执照附件请在导入后通过编辑供应商上传"],
        [],
        ["示例", "供应商名称", "供应商类别", "地址", "联系方式", "备注", "启停状态"],
        ["", "示例供应商", "原料", "示例地址", "联系人 13800000000", "", "启用"],
    ],
    "employee": [
        ["字段", "是否必填", "填写说明"],
        ["姓名", "必填", "最多 100 字符；允许同名，同名员工建议填写工号"],
        ["工号", "选填", "唯一，最多 50 字符"],
        ["职位", "选填", "最多 100 字符"],
        ["入职日期", "必填", "格式 YYYY-MM-DD"],
        ["离职日期", "选填", "格式 YYYY-MM-DD，不得早于入职日期"],
        ["负责操作", "选填", "多个用顿号或逗号分隔；可填中文或代码：入库、取样、原料领料、内包材领料、外包材领料、退料、过期处理、期初初始化（INBOUND、SAMPLE、ISSUE_RAW、ISSUE_INNER、ISSUE_OUTER、RETURN、EXPIRE、INITIAL_STOCK）"],
        ["备注", "选填", "最多 500 字符"],
        [],
        ["示例", "姓名", "工号", "职位", "入职日期", "离职日期", "负责操作", "备注"],
        ["", "张三", "EMP-001", "仓管员", "2026-01-01", "", "入库、原料领料、退料", ""],
    ],
    "sample": [
        ["字段", "是否必填", "填写说明"],
        ["入库单号", "推荐填写", "待取样入库单号（如 INB...）；与 物料+批号 至少提供一种，推荐填写入库单号"],
        ["物料编码", "选填", "辅助定位；填写后须与入库单/批次一致"],
        ["物料名称", "选填", "辅助定位；填写后须与入库单/批次一致"],
        ["批号", "选填", "使用入库单号时可选；使用物料定位时必填"],
        ["取样包装编号", "选填", "默认第 1 包；必须为该批次存在的包装编号"],
        ["取样数量", "选填", "原料最多三位小数，默认取系统默认取样数量（通常 0.06kg）；包材必须为整数，默认 1 pc"],
        ["取样时间", "选填", "格式 YYYY-MM-DD HH:mm:ss；不填按导入时当前时间，不得晚于当前时间且不得早于入库时间"],
        ["取样操作人", "选填", "可填员工姓名、工号或外来人员姓名；不填按默认取样操作人规则解析"],
        ["备注", "选填", "最多 500 字符"],
        ["", "", ""],
        ["说明", "", "同一入库单在表格中只能出现一次；取样后原料扣除取样量并生成流水，包材只登记取样留痕、不扣减包装余量；同一批次已取样后再导入会提示“该批次已取样，不能重复取样”"],
        [],
        ["示例", "入库单号", "物料编码", "物料名称", "批号", "取样包装编号", "取样数量", "取样时间", "取样操作人", "备注"],
        ["", "INB202612230001", "MAT-001", "示例原料", "LOT-001", "1", "0.060", "", "张三", ""],
    ],
}


def build_data_import_template(operation: str) -> tuple[bytes, str]:
    if operation not in DATA_OPERATION_LABELS:
        raise ValueError("不支持的导入操作")
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = SHEET_TITLES[operation]
    headers = HEADERS[operation]
    header_fill = PatternFill("solid", fgColor="0F5C55")
    header_font = Font(color="FFFFFF", bold=True)
    for col_index, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col_index, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.column_dimensions[get_column_letter(col_index)].width = 20 if len(header) <= 4 else 24
    sheet.freeze_panes = "A2"
    if operation == "material":
        sheet.column_dimensions["A"].width = 16
        sheet.column_dimensions["B"].width = 20
        sheet.column_dimensions["F"].width = 24
    elif operation == "supplier":
        sheet.column_dimensions["A"].width = 26
        sheet.column_dimensions["C"].width = 28
        sheet.column_dimensions["D"].width = 24
    elif operation == "employee":
        sheet.column_dimensions["A"].width = 16
        sheet.column_dimensions["D"].width = 16
        sheet.column_dimensions["E"].width = 16
        sheet.column_dimensions["F"].width = 42
    else:
        sheet.column_dimensions["A"].width = 22
        sheet.column_dimensions["B"].width = 16
        sheet.column_dimensions["C"].width = 20
        sheet.column_dimensions["D"].width = 20
        sheet.column_dimensions["G"].width = 22
        sheet.column_dimensions["H"].width = 18
    guide = workbook.create_sheet("填写说明")
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 14
    guide.column_dimensions["C"].width = 90
    for row_index, row_values in enumerate(TEMPLATE_GUIDES[operation], start=1):
        for col_index, value in enumerate(row_values, start=1):
            cell = guide.cell(row=row_index, column=col_index, value=value)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if row_index == 1:
                cell.font = Font(bold=True)
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    label = DATA_OPERATION_LABELS[operation]
    return output.getvalue(), f"{label}批量导入模板.xlsx"
