import io
from datetime import date, datetime, timedelta

from openpyxl import load_workbook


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


def test_inbound_bulk_import_template_preview_commit_and_idempotency(
    client, admin_headers, role_headers, material_factory
):
    raw = material_factory(code="BULK-IN-RAW", name="批量入库原料")
    packaging = material_factory(
        code="BULK-IN-PKG",
        name="批量入库包材",
        material_category="PACKAGING",
        packaging_kind="INNER",
    )
    raw_supplier = client.post(
        "/api/suppliers",
        json={"name": "批量原料供应商", "supplier_category": "RAW"},
        headers=admin_headers,
    )
    assert raw_supplier.status_code == 201, raw_supplier.text
    pkg_supplier = client.post(
        "/api/suppliers",
        json={"name": "批量包材供应商", "supplier_category": "PACKAGING"},
        headers=admin_headers,
    )
    assert pkg_supplier.status_code == 201, pkg_supplier.text
    tomorrow = (date.today() + timedelta(days=60)).isoformat()
    received = f"{(date.today() - timedelta(days=1)).isoformat()}T09:00:00+08:00"
    template = _download_template(client, admin_headers, "inbound")
    content = _build_upload(
        template,
        [
            [
                raw["name"],
                "",
                "BULK-IN-LOT-1",
                "10.000",
                2,
                "批量原料供应商",
                (date.today() - timedelta(days=2)).isoformat(),
                tomorrow,
                received,
                "",
                "批量入库测试",
            ],
            [
                packaging["name"],
                packaging["code"],
                "BULK-IN-LOT-2",
                "5",
                3,
                "批量包材供应商",
                "",
                tomorrow,
                "",
                "",
                "",
            ],
        ],
    )
    # 用户在 Excel 中查看并保存“填写说明”页签后，活动页签不是数据表，仍应自动识别数据表。
    workbook = load_workbook(io.BytesIO(content))
    workbook.active = workbook.sheetnames.index("填写说明")
    reordered = io.BytesIO()
    workbook.save(reordered)
    workbook.close()
    content = reordered.getvalue()
    before = client.get("/api/inbounds", headers=admin_headers).json()

    preview = _upload(
        client, admin_headers, "inbound", "preview", "入库.xlsx", content
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["total_rows"] == 2
    assert preview_body["valid_rows"] == 2
    assert preview_body["error_rows"] == 0
    assert preview_body["can_commit"] is True
    assert all(row["status"] == "valid" for row in preview_body["rows"])
    assert "批量入库原料" in preview_body["rows"][0]["data"]["material_name"]
    assert "5 pc/包" in preview_body["rows"][1]["summary"]
    assert client.get("/api/inbounds", headers=admin_headers).json() == before

    committed = _upload(
        client,
        admin_headers,
        "inbound",
        "commit",
        "入库.xlsx",
        content,
        batch_id="inbound-batch-1",
    )
    assert committed.status_code == 200, committed.text
    body = committed.json()
    assert body["total_rows"] == 2
    assert len(body["rows"]) == 2
    assert all(row["existing"] is False for row in body["rows"])
    assert all(row["order_no"].startswith("INB") for row in body["rows"])
    after = client.get("/api/inbounds", headers=admin_headers).json()
    assert len(after) == len(before) + 2

    retry = _upload(
        client,
        admin_headers,
        "inbound",
        "commit",
        "入库.xlsx",
        content,
        batch_id="inbound-batch-1",
    )
    assert retry.status_code == 200, retry.text
    assert all(row["existing"] is True for row in retry.json()["rows"])
    assert len(client.get("/api/inbounds", headers=admin_headers).json()) == len(after)

    assert client.get(
        "/api/bulk-imports/templates/inbound", headers=role_headers["viewer"]
    ).status_code == 403
    assert client.get(
        "/api/bulk-imports/templates/issue", headers=role_headers["production"]
    ).status_code == 200


def test_inbound_bulk_import_preview_reports_row_errors(
    client, admin_headers, material_factory
):
    raw = material_factory(code="BULK-ERR-RAW", name="批量错误原料")
    packaging = material_factory(
        code="BULK-ERR-PKG",
        name="批量错误包材",
        material_category="PACKAGING",
        packaging_kind="OUTER",
    )
    supplier = client.post(
        "/api/suppliers",
        json={"name": "错误测试原料供应商", "supplier_category": "RAW"},
        headers=admin_headers,
    )
    assert supplier.status_code == 201
    template = _download_template(client, admin_headers, "inbound")
    content = _build_upload(
        template,
        [
            [
                raw["name"],
                "",
                "ERR-LOT-1",
                "10.000",
                1,
                "不存在的供应商",
                "",
                (date.today() + timedelta(days=30)).isoformat(),
                "",
                "",
                "",
            ],
            [
                packaging["name"],
                "",
                "ERR-LOT-2",
                "1.500",
                1,
                "错误测试原料供应商",
                "",
                (date.today() + timedelta(days=30)).isoformat(),
                "",
                "",
                "",
            ],
        ],
    )
    preview = _upload(
        client, admin_headers, "inbound", "preview", "错误.xlsx", content
    )
    assert preview.status_code == 200, preview.text
    row1, row2 = preview.json()["rows"]
    assert row1["status"] == "valid"
    assert row2["status"] == "error"
    assert any("包材包装规格必须为整数" in item for item in row2["errors"])
    assert any("供应商类别" in item for item in row2["errors"])
    assert preview.json()["can_commit"] is False


def test_issue_bulk_import_preview_commit_and_insufficient_stock(
    client, admin_headers, material_factory
):
    raw = material_factory(code="BULK-IS-RAW", name="批量领用原料")
    packaging = material_factory(
        code="BULK-IS-PKG",
        name="批量领用包材",
        material_category="PACKAGING",
        packaging_kind="INNER",
    )
    expiry = (date.today() + timedelta(days=90)).isoformat()
    raw_stock = client.post(
        "/api/initial-stocks",
        json={
            "request_id": "bulk-is-init-raw",
            "material_id": raw["id"],
            "lot_number": "BULK-IS-RAW-LOT",
            "package_weight": "100.000",
            "supplier": "期初供应商",
            "production_date": (date.today() - timedelta(days=10)).isoformat(),
            "expiry_date": expiry,
            "received_at": f"{(date.today() - timedelta(days=5)).isoformat()}T09:00:00+08:00",
            "packages": [{"weight": "100.000", "opened": False}],
        },
        headers=admin_headers,
    )
    assert raw_stock.status_code == 201, raw_stock.text
    pkg_stock = client.post(
        "/api/initial-stocks",
        json={
            "request_id": "bulk-is-init-pkg",
            "material_id": packaging["id"],
            "lot_number": "BULK-IS-PKG-LOT",
            "package_weight": "20.000",
            "supplier": "期初供应商",
            "production_date": (date.today() - timedelta(days=10)).isoformat(),
            "expiry_date": expiry,
            "received_at": f"{(date.today() - timedelta(days=5)).isoformat()}T09:00:00+08:00",
            "packages": [{"weight": "20.000", "opened": False}],
        },
        headers=admin_headers,
    )
    assert pkg_stock.status_code == 201, pkg_stock.text

    template = _download_template(client, admin_headers, "issue")
    issued_at = f"{(date.today() - timedelta(days=1)).isoformat()}T10:00:00+08:00"
    content = _build_upload(
        template,
        [
            [raw["name"], raw["code"], "12.500", issued_at, "", "批量领用"],
            [packaging["name"], "", 5, issued_at, "", ""],
        ],
    )
    before = client.get("/api/issues", headers=admin_headers).json()
    preview = _upload(client, admin_headers, "issue", "preview", "领用.xlsx", content)
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["can_commit"] is True, [(r["row_number"], r["status"], r["errors"]) for r in preview_body["rows"]]
    assert preview_body["valid_rows"] == 2
    assert "预计领取" in preview_body["rows"][0]["summary"]
    assert preview_body["rows"][1]["data"]["expected_return_weight"] == "15.000"
    assert client.get("/api/issues", headers=admin_headers).json() == before

    committed = _upload(
        client,
        admin_headers,
        "issue",
        "commit",
        "领用.xlsx",
        content,
        batch_id="issue-batch-1",
    )
    assert committed.status_code == 200, committed.text
    body = committed.json()
    assert len(body["rows"]) == 2
    assert all(row["order_no"].startswith("ISS") for row in body["rows"])
    after = client.get("/api/issues", headers=admin_headers).json()
    assert len(after) == len(before) + 2
    created = [item for item in after if item["id"] in {row["order_id"] for row in body["rows"]}]
    raw_issue = next(item for item in created if item["material"]["id"] == raw["id"])
    assert raw_issue["actual_weight"] == "100.000"
    assert raw_issue["expected_return_weight"] == "87.500"
    pkg_issue = next(item for item in created if item["material"]["id"] == packaging["id"])
    assert pkg_issue["actual_weight"] == "20.000"
    assert pkg_issue["expected_return_weight"] == "15.000"

    order_ids = [row["order_id"] for row in body["rows"]]
    picking = client.post(
        "/api/issues/picking-list",
        json={"order_ids": order_ids},
        headers=admin_headers,
    )
    assert picking.status_code == 200, picking.text
    picking_rows = picking.json()["rows"]
    assert len(picking_rows) == 2
    raw_pick = next(row for row in picking_rows if row["material_id"] == raw["id"])
    assert raw_pick["lot_number"] == "BULK-IS-RAW-LOT"
    assert raw_pick["requested_weight"] == "12.500"
    assert raw_pick["issued_weight"] == "100.000"
    assert raw_pick["return_weight"] == "87.500"
    assert raw_pick["unit"] == "kg"
    pkg_pick = next(
        row for row in picking_rows if row["material_id"] == packaging["id"]
    )
    assert pkg_pick["lot_number"] == "BULK-IS-PKG-LOT"
    assert pkg_pick["requested_weight"] == "5.000"
    assert pkg_pick["issued_weight"] == "20.000"
    assert pkg_pick["return_weight"] == "15.000"
    assert pkg_pick["unit"] == "pc"

    exported = client.post(
        "/api/issues/picking-list/export",
        json={"order_ids": order_ids},
        headers=admin_headers,
    )
    assert exported.status_code == 200, exported.text
    assert "spreadsheetml" in exported.headers["content-type"]
    assert "picking_list.xlsx" in exported.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(exported.content), data_only=True)
    sheet = workbook.active
    export_rows = list(sheet.iter_rows(values_only=True))
    workbook.close()
    assert list(export_rows[0]) == [
        "序号",
        "原料名称",
        "原料编码",
        "批号",
        "请领数量",
        "该批领料数量",
        "退料数量",
        "单位",
    ]
    assert len(export_rows) == 3
    assert list(export_rows[1]) == [
        1,
        raw["name"],
        raw["code"],
        "BULK-IS-RAW-LOT",
        12.5,
        100.0,
        87.5,
        "kg",
    ]
    assert list(export_rows[2]) == [
        2,
        packaging["name"],
        packaging["code"],
        "BULK-IS-PKG-LOT",
        5.0,
        20.0,
        15.0,
        "pc",
    ]

    retry = _upload(
        client,
        admin_headers,
        "issue",
        "commit",
        "领用.xlsx",
        content,
        batch_id="issue-batch-1",
    )
    assert retry.status_code == 200, retry.text
    assert all(row["existing"] is True for row in retry.json()["rows"])
    assert all(row["order_id"] is not None for row in retry.json()["rows"])
    retry_picking = client.post(
        "/api/issues/picking-list",
        json={"order_ids": [row["order_id"] for row in retry.json()["rows"]]},
        headers=admin_headers,
    )
    assert retry_picking.status_code == 200
    assert len(retry_picking.json()["rows"]) == 2

    # 库存已被上一批领走，再导入同样内容预校验应发现不足。
    insufficient = _upload(
        client, admin_headers, "issue", "preview", "领用.xlsx", content
    )
    assert insufficient.status_code == 200, insufficient.text
    body = insufficient.json()
    assert body["can_commit"] is False
    assert body["error_rows"] >= 1
    assert any("库存" in item or "不足" in item for item in body["rows"][0]["errors"])

    # 整批事务：第二批包含一行不足时，不产生任何新单据。
    second_content = _build_upload(
        template,
        [
            [raw["name"], "", "1.000", issued_at, "", ""],
            [packaging["name"], "", 5, issued_at, "", ""],
        ],
    )
    before_second = client.get("/api/issues", headers=admin_headers).json()
    failed = _upload(
        client,
        admin_headers,
        "issue",
        "commit",
        "领用2.xlsx",
        second_content,
        batch_id="issue-batch-2",
    )
    assert failed.status_code == 400
    assert "回滚" in failed.json()["detail"] or "库存" in failed.json()["detail"]
    assert len(client.get("/api/issues", headers=admin_headers).json()) == len(before_second)
