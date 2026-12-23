from __future__ import annotations

import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.enums import MaterialCategory
from app.models.transaction import IssueOrder
from app.schemas.picking import PickingListResponse, PickingListRow
from app.services.issue_serializers import serialize_issue
from app.services.issues import issue_load_options

ZERO = Decimal("0.000")


def get_picking_list(db: Session, order_ids: list[int]) -> PickingListResponse:
    unique_ids = list(dict.fromkeys(order_ids))
    orders = db.scalars(
        select(IssueOrder)
        .where(IssueOrder.id.in_(unique_ids))
        .options(*issue_load_options())
    ).all()
    by_id = {order.id: order for order in orders}
    missing = [order_id for order_id in unique_ids if order_id not in by_id]
    if missing:
        raise ValueError(
            "领用单不存在：" + "、".join(str(item) for item in missing)
        )
    rows: list[PickingListRow] = []
    index = 1
    for order_id in unique_ids:
        issue = serialize_issue(by_id[order_id])
        is_packaging = issue.material.material_category == MaterialCategory.PACKAGING
        unit = "pc" if is_packaging else (issue.material.unit or "kg")
        packages = list(issue.packages)
        return_total = (
            issue.return_order.return_weight
            if issue.return_order is not None
            else issue.expected_return_weight
        )
        if not packages:
            rows.append(
                PickingListRow(
                    index=index,
                    issue_id=issue.id,
                    order_no=issue.order_no,
                    material_id=issue.material.id,
                    material_name=issue.material.name,
                    material_code=issue.material.code,
                    unit=unit,
                    is_packaging=is_packaging,
                    lot_id=0,
                    lot_number="—",
                    requested_weight=issue.requested_weight,
                    issued_weight=issue.actual_weight,
                    return_weight=return_total,
                )
            )
            index += 1
            continue
        lot_order: list[int] = []
        lot_info: dict[int, dict] = {}
        for package in packages:
            if package.lot_id not in lot_info:
                lot_info[package.lot_id] = {
                    "lot_number": package.lot_number,
                    "material_id": package.material_id,
                    "material_name": package.material_name,
                    "material_code": package.material_code,
                    "issued_weight": ZERO,
                }
                lot_order.append(package.lot_id)
            lot_info[package.lot_id]["issued_weight"] += package.weight
        return_lot_id = (
            issue.return_order.lot_id
            if issue.return_order is not None
            and issue.return_order.lot_id in lot_info
            else packages[-1].lot_id
        )
        allocations: list[Decimal] = []
        remaining_requested = issue.requested_weight
        for lot_id in lot_order:
            issued_weight = lot_info[lot_id]["issued_weight"]
            allocated = (
                min(issued_weight, remaining_requested)
                if remaining_requested > ZERO
                else ZERO
            )
            allocations.append(allocated)
            remaining_requested -= allocated
        if remaining_requested > ZERO and allocations:
            allocations[-1] += remaining_requested
        for position, lot_id in enumerate(lot_order):
            info = lot_info[lot_id]
            rows.append(
                PickingListRow(
                    index=index,
                    issue_id=issue.id,
                    order_no=issue.order_no,
                    material_id=info["material_id"],
                    material_name=info["material_name"],
                    material_code=info["material_code"],
                    unit=unit,
                    is_packaging=is_packaging,
                    lot_id=lot_id,
                    lot_number=info["lot_number"],
                    requested_weight=allocations[position],
                    issued_weight=info["issued_weight"],
                    return_weight=(
                        return_total if lot_id == return_lot_id else ZERO
                    ),
                )
            )
            index += 1
    return PickingListResponse(rows=rows)


def build_picking_workbook(rows: list[PickingListRow]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "领料单明细"
    headers = [
        "序号",
        "原料名称",
        "原料编码",
        "批号",
        "请领数量",
        "该批领料数量",
        "退料数量",
        "单位",
    ]
    header_fill = PatternFill("solid", fgColor="0F5C55")
    header_font = Font(color="FFFFFF", bold=True)
    thin = Side(style="thin", color="D0D7DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for col_index, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=col_index, value=header)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
    for row_index, row in enumerate(rows, start=2):
        values = [
            row.index,
            row.material_name,
            row.material_code,
            row.lot_number,
            float(row.requested_weight),
            float(row.issued_weight),
            float(row.return_weight),
            row.unit,
        ]
        for col_index, value in enumerate(values, start=1):
            cell = sheet.cell(row=row_index, column=col_index, value=value)
            cell.border = border
            if col_index in (1, 8):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif col_index in (5, 6, 7):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = "0" if row.is_packaging else "0.000"
            else:
                cell.alignment = Alignment(vertical="center")
    widths = [7, 20, 16, 20, 12, 16, 12, 8]
    for col_index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(col_index)].width = width
    sheet.freeze_panes = "A2"
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()
