import io
from datetime import date, timedelta

from openpyxl import load_workbook

from tests.test_inbounds import make_inbound_payload


def _download_template(client, headers, operation):
    response = client.get(
        f"/api/bulk-imports/templates/{operation}", headers=headers
    )
    assert response.status_code == 200, response.text
    assert "spreadsheetml" in response.headers["content-type"]
    return response.content


def _build_upload(template_bytes, rows):
    workbook = load_workbook(io.BytesIO(template_bytes))
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def _upload(client, headers, operation, action, filename, content, batch_id=None):
    data = {}
    if batch_id is not None:
        data["batch_id"] = batch_id
    return client.post(
        f"/api/bulk-imports/{operation}/{action}",
        files={
            "file": (
                filename,
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data=data,
        headers=headers,
    )


def test_material_bulk_import_preview_commit_and_validation(
    client, admin_headers, role_headers
):
    supplier = client.post(
        "/api/suppliers",
        json={"name": "导入原料供应商", "supplier_category": "RAW"},
        headers=admin_headers,
    )
    assert supplier.status_code == 201, supplier.text
    template = _download_template(client, admin_headers, "material")
    content = _build_upload(
        template,
        [
            ["MAT-IMP-RAW", "导入原料", "原料", "", "kg", "导入原料供应商", "启用"],
            ["MAT-IMP-PKG", "导入包材", "包材", "内包材", "kg", "", "停用"],
        ],
    )
    preview = _upload(client, admin_headers, "material", "preview", "原料.xlsx", content)
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["valid_rows"] == 2
    assert preview_body["error_rows"] == 0
    assert preview_body["can_commit"] is True
    assert preview_body["rows"][0]["data"]["category_label"] == "原料"
    assert preview_body["rows"][1]["data"]["category_label"] == "包材"
    assert preview_body["rows"][1]["data"]["packaging_kind_label"] == "内包材"
    assert preview_body["rows"][1]["data"]["unit"] == "pc"
    assert preview_body["rows"][1]["data"]["status_label"] == "停用"

    committed = _upload(
        client,
        admin_headers,
        "material",
        "commit",
        "原料.xlsx",
        content,
        batch_id="material-batch-1",
    )
    assert committed.status_code == 200, committed.text
    assert committed.json()["total_rows"] == 2
    materials = client.get(
        "/api/materials", params={"keyword": "MAT-IMP"}, headers=admin_headers
    ).json()
    by_code = {item["code"]: item for item in materials}
    assert by_code["MAT-IMP-RAW"]["name"] == "导入原料"
    assert by_code["MAT-IMP-RAW"]["material_category"] == "RAW"
    assert by_code["MAT-IMP-RAW"]["packaging_kind"] is None
    assert by_code["MAT-IMP-RAW"]["unit"] == "kg"
    assert by_code["MAT-IMP-RAW"]["supplier"] == "导入原料供应商"
    assert by_code["MAT-IMP-RAW"]["is_active"] is True
    assert by_code["MAT-IMP-PKG"]["material_category"] == "PACKAGING"
    assert by_code["MAT-IMP-PKG"]["packaging_kind"] == "INNER"
    assert by_code["MAT-IMP-PKG"]["unit"] == "pc"
    assert by_code["MAT-IMP-PKG"]["is_active"] is False

    duplicate = _upload(
        client, admin_headers, "material", "preview", "原料.xlsx", content
    ).json()
    assert duplicate["error_rows"] == 2
    assert duplicate["can_commit"] is False
    assert all("物料编码已存在" in row["errors"][0] for row in duplicate["rows"])

    error_content = _build_upload(
        template,
        [
            ["MAT-IMP-ERR1", "错误包材", "包材", "", "", "导入原料供应商", "启用"],
            ["MAT-IMP-DUP", "重复1", "原料", "", "kg", "", "启用"],
            ["MAT-IMP-DUP", "重复2", "原料", "", "kg", "", "启用"],
            ["MAT-IMP-BAD", "错误类别", "其他", "", "kg", "", "启用"],
        ],
    )
    error_preview = _upload(
        client, admin_headers, "material", "preview", "错误原料.xlsx", error_content
    )
    assert error_preview.status_code == 200, error_preview.text
    error_rows = error_preview.json()["rows"]
    assert any("包材必须填写包材分类" in item for item in error_rows[0]["errors"])
    assert any("供应商类别" in item for item in error_rows[0]["errors"])
    assert any("物料编码在表格中重复" in item for item in error_rows[1]["errors"])
    assert any("物料编码在表格中重复" in item for item in error_rows[2]["errors"])
    assert any("物料类别只能填写" in item for item in error_rows[3]["errors"])

    denied = client.get(
        "/api/bulk-imports/templates/material", headers=role_headers["viewer"]
    )
    assert denied.status_code == 403


def test_supplier_bulk_import_and_duplicate(client, admin_headers, role_headers):
    template = _download_template(client, admin_headers, "supplier")
    content = _build_upload(
        template,
        [
            ["导入供应商A", "原料", "地址A", "张三 13800000000", "备注A", "启用"],
            ["导入供应商B", "包材", "", "", "", "停用"],
        ],
    )
    preview = _upload(client, admin_headers, "supplier", "preview", "供应商.xlsx", content)
    assert preview.status_code == 200, preview.text
    assert preview.json()["valid_rows"] == 2
    assert preview.json()["can_commit"] is True
    committed = _upload(
        client,
        admin_headers,
        "supplier",
        "commit",
        "供应商.xlsx",
        content,
        batch_id="supplier-batch-1",
    )
    assert committed.status_code == 200, committed.text
    suppliers = client.get(
        "/api/suppliers", params={"keyword": "导入供应商"}, headers=admin_headers
    ).json()
    by_name = {item["name"]: item for item in suppliers}
    assert by_name["导入供应商A"]["supplier_category"] == "RAW"
    assert by_name["导入供应商A"]["address"] == "地址A"
    assert by_name["导入供应商A"]["contact"] == "张三 13800000000"
    assert by_name["导入供应商A"]["remark"] == "备注A"
    assert by_name["导入供应商A"]["is_active"] is True
    assert by_name["导入供应商B"]["supplier_category"] == "PACKAGING"
    assert by_name["导入供应商B"]["is_active"] is False

    duplicate = _upload(
        client, admin_headers, "supplier", "preview", "供应商.xlsx", content
    ).json()
    assert duplicate["error_rows"] == 2
    assert all("供应商名称已存在" in row["errors"][0] for row in duplicate["rows"])
    assert client.get(
        "/api/bulk-imports/templates/supplier", headers=role_headers["viewer"]
    ).status_code == 403


def test_employee_bulk_import_and_validation(client, admin_headers, role_headers):
    template = _download_template(client, admin_headers, "employee")
    content = _build_upload(
        template,
        [
            ["批量员工甲", "EMP-IMP-1", "仓管员", "2026-01-01", "", "原料领料、退料、入库", "备注甲"],
            ["批量员工乙", "", "操作员", "2026-02-01", "2026-12-31", "ISSUE_INNER/EXPIRE", ""],
        ],
    )
    preview = _upload(client, admin_headers, "employee", "preview", "员工.xlsx", content)
    assert preview.status_code == 200, preview.text
    assert preview.json()["valid_rows"] == 2
    assert preview.json()["rows"][0]["data"]["operations_label"] == "入库、原料领料、退料"
    assert preview.json()["rows"][1]["data"]["operations_label"] == "内包材领料、过期处理"
    committed = _upload(
        client,
        admin_headers,
        "employee",
        "commit",
        "员工.xlsx",
        content,
        batch_id="employee-batch-1",
    )
    assert committed.status_code == 200, committed.text
    employees = client.get(
        "/api/employees", params={"keyword": "批量员工"}, headers=admin_headers
    ).json()
    by_name = {item["name"]: item for item in employees}
    assert by_name["批量员工甲"]["employee_no"] == "EMP-IMP-1"
    assert by_name["批量员工甲"]["position"] == "仓管员"
    assert by_name["批量员工甲"]["hire_date"] == "2026-01-01"
    assert by_name["批量员工甲"]["responsible_operations"] == ["INBOUND", "ISSUE_RAW", "RETURN"]
    assert by_name["批量员工乙"]["leave_date"] == "2026-12-31"
    assert by_name["批量员工乙"]["responsible_operations"] == ["ISSUE_INNER", "EXPIRE"]

    error_content = _build_upload(
        template,
        [
            ["错误员工1", "EMP-IMP-1", "", "2026-01-01", "", "", ""],
            ["错误员工2", "EMP-DUP", "", "2026-01-01", "", "", ""],
            ["错误员工3", "EMP-DUP", "", "2026-01-01", "", "", ""],
            ["错误员工4", "EMP-DATE", "", "2026-12-31", "2026-01-01", "", ""],
            ["错误员工5", "EMP-OP", "", "2026-01-01", "", "错误操作", ""],
        ],
    )
    error_preview = _upload(
        client, admin_headers, "employee", "preview", "错误员工.xlsx", error_content
    )
    assert error_preview.status_code == 200, error_preview.text
    rows = error_preview.json()["rows"]
    assert any("员工工号已存在" in item for item in rows[0]["errors"])
    assert any("工号在表格中重复" in item for item in rows[1]["errors"])
    assert any("工号在表格中重复" in item for item in rows[2]["errors"])
    assert any("离职日期不能早于入职日期" in item for item in rows[3]["errors"])
    assert any("不支持的操作类型" in item for item in rows[4]["errors"])
    assert client.get(
        "/api/bulk-imports/templates/employee", headers=role_headers["viewer"]
    ).status_code == 403
