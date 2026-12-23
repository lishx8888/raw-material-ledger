import io
from datetime import date, timedelta

from openpyxl import load_workbook

from tests.issue_helpers import issue_payload


def _create_initial_lot(
    client,
    headers,
    material_id: int,
    request_id: str,
    lot_number: str,
    weight: str,
    received_at: str,
):
    response = client.post(
        "/api/initial-stocks",
        json={
            "request_id": request_id,
            "material_id": material_id,
            "lot_number": lot_number,
            "package_weight": weight,
            "supplier": "期初供应商",
            "production_date": (date.today() - timedelta(days=5)).isoformat(),
            "expiry_date": (date.today() + timedelta(days=60)).isoformat(),
            "received_at": received_at,
            "packages": [{"weight": weight, "opened": False}],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text


def test_picking_list_splits_multiple_lots_and_exports(
    client, admin_headers, role_headers, material_factory
):
    material = material_factory(code="PICK-MULTI", name="跨批次领用原料")
    _create_initial_lot(
        client,
        admin_headers,
        material["id"],
        "pick-init-1",
        "PICK-LOT-1",
        "10.000",
        "2026-12-18T09:00:00+08:00",
    )
    _create_initial_lot(
        client,
        admin_headers,
        material["id"],
        "pick-init-2",
        "PICK-LOT-2",
        "15.000",
        "2026-12-18T10:00:00+08:00",
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "pick-multi-issue", "12.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()
    assert issue_body["actual_weight"] == "25.000"
    assert issue_body["expected_return_weight"] == "13.000"

    response = client.post(
        "/api/issues/picking-list",
        json={"order_ids": [issue_body["id"]]},
        headers=role_headers["viewer"],
    )
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert len(rows) == 2
    first, second = rows
    assert first["lot_number"] == "PICK-LOT-1"
    assert first["issued_weight"] == "10.000"
    assert first["requested_weight"] == "10.000"
    assert first["return_weight"] == "0.000"
    assert second["lot_number"] == "PICK-LOT-2"
    assert second["issued_weight"] == "15.000"
    assert second["requested_weight"] == "2.000"
    assert second["return_weight"] == "13.000"
    assert sum(float(row["issued_weight"]) for row in rows) == 25.0
    assert sum(float(row["requested_weight"]) for row in rows) == 12.0
    assert sum(float(row["return_weight"]) for row in rows) == 13.0
    for row in rows:
        assert float(row["issued_weight"]) - float(row["requested_weight"]) == float(row["return_weight"])

    exported = client.post(
        "/api/issues/picking-list/export",
        json={"order_ids": [issue_body["id"]]},
        headers=admin_headers,
    )
    assert exported.status_code == 200, exported.text
    workbook = load_workbook(io.BytesIO(exported.content), data_only=True)
    sheet = workbook.active
    sheet_rows = list(sheet.iter_rows(values_only=True))
    assert list(sheet_rows[0]) == [
        "序号",
        "原料名称",
        "原料编码",
        "批号",
        "请领数量",
        "该批领料数量",
        "退料数量",
        "单位",
    ]
    assert len(sheet_rows) == 3
    assert list(sheet_rows[1])[3:7] == ["PICK-LOT-1", 10.0, 10.0, 0.0]
    assert list(sheet_rows[2])[3:7] == ["PICK-LOT-2", 2.0, 15.0, 13.0]
    assert sheet.cell(row=2, column=6).number_format == "0.000"
    workbook.close()

    missing = client.post(
        "/api/issues/picking-list",
        json={"order_ids": [999999]},
        headers=admin_headers,
    )
    assert missing.status_code == 400
    assert "领用单不存在" in missing.json()["detail"]
    unauthorized = client.post(
        "/api/issues/picking-list",
        json={"order_ids": [issue_body["id"]]},
    )
    assert unauthorized.status_code == 401
