import csv
import io
from datetime import date, timedelta

from tests.issue_helpers import create_sampled_lot, issue_payload
from tests.stock_helpers import initial_stock_payload
from tests.test_inbounds import make_inbound_payload


def test_packaging_kind_create_update_and_raw_clears(client, admin_headers, material_factory):
    inner = client.post(
        "/api/materials",
        json={
            "code": "PK-KIND-INNER",
            "name": "内包材测试",
            "material_category": "PACKAGING",
            "packaging_kind": "INNER",
            "supplier": None,
            "unit": "kg",
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert inner.status_code == 201, inner.text
    assert inner.json()["unit"] == "pc"
    assert inner.json()["packaging_kind"] == "INNER"

    default_outer = material_factory(
        code="PK-KIND-DEFAULT", name="默认外包材", material_category="PACKAGING"
    )
    assert default_outer["packaging_kind"] == "OUTER"

    invalid = client.post(
        "/api/materials",
        json={
            "code": "PK-KIND-BAD",
            "name": "非法包材类型",
            "material_category": "PACKAGING",
            "packaging_kind": "OTHER",
            "supplier": None,
            "unit": "pc",
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert invalid.status_code == 422

    raw = client.post(
        "/api/materials",
        json={
            "code": "RAW-KIND-1",
            "name": "原料忽略包材类型",
            "material_category": "RAW",
            "packaging_kind": "INNER",
            "supplier": None,
            "unit": "kg",
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert raw.status_code == 201, raw.text
    assert raw.json()["packaging_kind"] is None

    changed = client.patch(
        f"/api/materials/{inner.json()['id']}",
        json={"packaging_kind": "OUTER"},
        headers=admin_headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["packaging_kind"] == "OUTER"
    assert changed.json()["unit"] == "pc"

    converted = client.patch(
        f"/api/materials/{raw.json()['id']}",
        json={"material_category": "PACKAGING"},
        headers=admin_headers,
    )
    assert converted.status_code == 200, converted.text
    assert converted.json()["packaging_kind"] == "OUTER"
    assert converted.json()["unit"] == "pc"

    back_to_raw = client.patch(
        f"/api/materials/{default_outer['id']}",
        json={"material_category": "RAW"},
        headers=admin_headers,
    )
    assert back_to_raw.status_code == 200, back_to_raw.text
    assert back_to_raw.json()["packaging_kind"] is None
    assert back_to_raw.json()["unit"] == "kg"


def test_packaging_sampling_is_lossless_without_ledger_sample_rows(
    client, admin_headers, material_factory
):
    packaging = material_factory(
        code="PKG-001", name="包材纸盒", material_category="PACKAGING"
    )
    raw = material_factory(code="RAW-001", name="原料测试")
    assert packaging["material_category"] == "PACKAGING"
    assert packaging["unit"] == "pc"
    assert raw["material_category"] == "RAW"
    assert raw["unit"] == "kg"

    filtered = client.get(
        "/api/materials",
        params={"material_category": "PACKAGING"},
        headers=admin_headers,
    ).json()
    assert {row["id"] for row in filtered} >= {packaging["id"]}
    assert all(row["material_category"] == "PACKAGING" for row in filtered)

    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            packaging["id"],
            "pkg-inbound",
            "PKG-LOT-1",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()

    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "pkg-sample",
            "package_id": inbound_body["packages"][0]["id"],
            "sample_weight": "1.000",
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    sampled_body = sampled.json()
    assert sampled_body["status"] == "COMPLETED"
    assert sampled_body["lot_status"] == "ACTIVE"
    assert sampled_body["sample"]["sample_weight"] == "1.000"
    assert sampled_body["packages"][0]["current_weight"] == "10.000"
    assert sampled_body["packages"][0]["opened"] is False
    assert sampled_body["packages"][0]["status"] == "AVAILABLE"

    records = client.get("/api/inbounds/samples", headers=admin_headers).json()
    assert any(
        row["id"] == sampled_body["sample"]["id"]
        and row["lot_number"] == "PKG-LOT-1"
        for row in records
    )

    ledger = client.get(
        "/api/ledger",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in ledger] == ["INBOUND"]
    assert ledger[0]["quantity"] == "10.000"
    assert ledger[0]["lot_lines"][0]["balance_weight"] == "10.000"

    exported = client.get(
        "/api/ledger/export",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    )
    exported_rows = list(
        csv.reader(io.StringIO(exported.content.decode("utf-8-sig")))
    )
    assert exported_rows[0] == [
        "入库时间",
        "入库数量 pc",
        "出库时间",
        "出库数量 pc",
        "库存剩余 pc",
        "操作者",
        "备注",
        "批号",
        "原料名称",
    ]
    rows = exported_rows[1:]
    assert len(rows) == 1
    assert rows[0][1] == "10"
    assert rows[0][6] == "入库"
    assert rows[0][7] == "PKG-LOT-1"
    assert rows[0][8] == "包材纸盒"

    # 更正包材取样记录只更新留痕信息，不改变库存和台账。
    sample_id = sampled_body["sample"]["id"]
    edited = client.patch(
        f"/api/inbounds/samples/{sample_id}",
        json={
            "request_id": "pkg-sample-edit",
            "reason": "更正取样留痕",
            "sample_weight": "2.000",
        },
        headers=admin_headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["sample"]["sample_weight"] == "2.000"
    assert edited.json()["packages"][0]["current_weight"] == "10.000"
    ledger_after_edit = client.get(
        "/api/ledger",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in ledger_after_edit] == ["INBOUND"]

    # 包材后续领料、退料仍正常计入库存和台账。
    issue = client.post(
        "/api/issues",
        json=issue_payload(packaging["id"], "pkg-issue", "1.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()
    assert issue_body["actual_weight"] == "10.000"
    assert issue_body["expected_return_weight"] == "9.000"
    returned = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={"request_id": "pkg-return"},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    ledger = client.get(
        "/api/ledger",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in ledger] == [
        "INBOUND",
        "ISSUE",
        "RETURN",
    ]
    assert [entry["balance_weight"] for entry in ledger] == [
        "10.000",
        "0.000",
        "9.000",
    ]


def test_material_category_change_replays_and_removes_raw_sample_effect(
    client, admin_headers, material_factory
):
    bad = client.post(
        "/api/materials",
        json={
            "code": "BAD-CATEGORY",
            "name": "错误类别",
            "material_category": "OTHER",
            "supplier": None,
            "unit": "kg",
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert bad.status_code == 422

    material = material_factory(code="CONV-001", name="类别转换物料")
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "conv-inbound",
            "CONV-LOT-1",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "conv-sample",
            "package_id": inbound_body["packages"][0]["id"],
            "sample_weight": "0.060",
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    assert sampled.json()["packages"][0]["current_weight"] == "9.940"
    raw_ledger = client.get(
        "/api/ledger",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in raw_ledger] == [
        "INBOUND",
        "SAMPLE",
    ]

    converted = client.patch(
        f"/api/materials/{material['id']}",
        json={"material_category": "PACKAGING"},
        headers=admin_headers,
    )
    assert converted.status_code == 200, converted.text
    assert converted.json()["material_category"] == "PACKAGING"
    assert converted.json()["unit"] == "pc"

    detail = client.get(
        f"/api/inbounds/{inbound_body['id']}", headers=admin_headers
    ).json()
    assert detail["packages"][0]["current_weight"] == "10.000"
    assert detail["sample"]["sample_weight"] == "0.060"
    ledger = client.get(
        "/api/ledger",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in ledger] == ["INBOUND"]
    assert ledger[0]["lot_lines"][0]["balance_weight"] == "10.000"

    versions = client.get(
        "/api/ledger/transactions/conv-sample/versions", headers=admin_headers
    )
    assert versions.status_code == 200, versions.text
    assert all(not entry["is_current"] for entry in versions.json())


def test_packaging_quantities_must_be_integers_across_entry_points(
    client, admin_headers, material_factory
):
    packaging = material_factory(
        code="PKG-INT-001", name="包材整数校验", material_category="PACKAGING"
    )
    raw = material_factory(code="RAW-INT-001", name="原料小数校验")

    bad_inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            packaging["id"],
            "pkg-int-bad-inbound",
            "PKG-INT-LOT-BAD",
            package_weight="1.500",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert bad_inbound.status_code == 400
    assert "包材包装规格必须为整数" in bad_inbound.json()["detail"]

    bad_initial_weight = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            packaging["id"],
            "pkg-int-init-bad-spec",
            "PKG-INT-INIT-1",
            [{"weight": "1.000", "opened": False}],
            package_weight="2.500",
        ),
        headers=admin_headers,
    )
    assert bad_initial_weight.status_code == 400
    assert "包材包装规格必须为整数" in bad_initial_weight.json()["detail"]

    bad_initial_package = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            packaging["id"],
            "pkg-int-init-bad-pkg",
            "PKG-INT-INIT-2",
            [{"weight": "1.500", "opened": False}],
            package_weight="10.000",
        ),
        headers=admin_headers,
    )
    assert bad_initial_package.status_code == 400
    assert "包材期初余量必须为整数" in bad_initial_package.json()["detail"]

    # 原料仍允许三位小数。
    raw_inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            raw["id"],
            "raw-int-inbound",
            "RAW-INT-LOT-1",
            package_weight="1.500",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert raw_inbound.status_code == 201, raw_inbound.text

    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            packaging["id"],
            "pkg-int-inbound",
            "PKG-INT-LOT-1",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()

    # 未显式填写取样量时，包材默认取整数 1 而非 kg 默认值 0.060。
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "pkg-int-sample",
            "package_id": inbound_body["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    sampled_body = sampled.json()
    assert sampled_body["sample"]["sample_weight"] == "1.000"

    sample_id = sampled_body["sample"]["id"]
    bad_sample_edit = client.patch(
        f"/api/inbounds/samples/{sample_id}",
        json={
            "request_id": "pkg-int-sample-edit",
            "reason": "整数校验",
            "sample_weight": "1.500",
        },
        headers=admin_headers,
    )
    assert bad_sample_edit.status_code == 400
    assert "包材取样数量必须为整数" in bad_sample_edit.json()["detail"]

    bad_inbound_edit = client.patch(
        f"/api/inbounds/{inbound_body['id']}",
        json={
            "request_id": "pkg-int-inbound-edit",
            "reason": "整数校验",
            "package_weight": "2.500",
        },
        headers=admin_headers,
    )
    assert bad_inbound_edit.status_code == 400
    assert "包材包装规格必须为整数" in bad_inbound_edit.json()["detail"]

    bad_preview = client.post(
        "/api/issues/preview",
        json={"material_id": packaging["id"], "requested_weight": "1.500"},
        headers=admin_headers,
    )
    assert bad_preview.status_code == 400
    assert "包材领用数量必须为整数" in bad_preview.json()["detail"]

    bad_issue = client.post(
        "/api/issues",
        json=issue_payload(packaging["id"], "pkg-int-issue-bad", "1.500"),
        headers=admin_headers,
    )
    assert bad_issue.status_code == 400
    assert "包材领用数量必须为整数" in bad_issue.json()["detail"]

    issue = client.post(
        "/api/issues",
        json=issue_payload(packaging["id"], "pkg-int-issue", "1.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()

    bad_issue_edit = client.patch(
        f"/api/issues/{issue_body['id']}",
        json={
            "request_id": "pkg-int-issue-edit",
            "reason": "整数校验",
            "requested_weight": "2.500",
        },
        headers=admin_headers,
    )
    assert bad_issue_edit.status_code == 400
    assert "包材领用数量必须为整数" in bad_issue_edit.json()["detail"]

    exported = client.get(
        "/api/ledger/export",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    )
    exported_rows = list(
        csv.reader(io.StringIO(exported.content.decode("utf-8-sig")))
    )
    assert exported_rows[0][1] == "入库数量 pc"
    assert all(".000" not in cell for row in exported_rows[1:] for cell in row[1:5])


def test_packaging_return_allows_manual_integer_quantity_within_expected(
    client, admin_headers, material_factory
):
    packaging = material_factory(
        code="PKG-RET-001", name="包材手改退料", material_category="PACKAGING"
    )
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            packaging["id"],
            "pkg-ret-inbound",
            "PKG-RET-LOT-1",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "pkg-ret-sample",
            "package_id": inbound_body["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text

    issue = client.post(
        "/api/issues",
        json=issue_payload(packaging["id"], "pkg-ret-issue", "2.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()
    assert issue_body["actual_weight"] == "10.000"
    assert issue_body["expected_return_weight"] == "8.000"

    non_integer = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={"request_id": "pkg-ret-decimal", "return_weight": "7.500"},
        headers=admin_headers,
    )
    assert non_integer.status_code == 400
    assert "包材退料数量必须为整数" in non_integer.json()["detail"]

    too_large = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={"request_id": "pkg-ret-too-large", "return_weight": "9.000"},
        headers=admin_headers,
    )
    assert too_large.status_code == 400
    assert "退料数量不能高于理论退料数量" in too_large.json()["detail"]

    returned = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={"request_id": "pkg-ret-manual", "return_weight": "7.000"},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    returned_body = returned.json()
    assert returned_body["status"] == "CLOSED"
    assert returned_body["expected_return_weight"] == "8.000"
    assert returned_body["returned_weight"] == "7.000"
    assert returned_body["return_order"]["return_weight"] == "7.000"
    assert returned_body["return_order"]["returned_package"]["current_weight"] == "7.000"
    assert returned_body["return_order"]["returned_package"]["status"] == "AVAILABLE"

    ledger = client.get(
        "/api/ledger",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in ledger] == [
        "INBOUND",
        "ISSUE",
        "RETURN",
    ]
    assert [entry["balance_weight"] for entry in ledger] == ["10.000", "0.000", "7.000"]

    # 原料退料仍不可手改数量。
    raw = material_factory(code="RAW-RET-001", name="原料退料锁定")
    create_sampled_lot(
        client,
        admin_headers,
        raw["id"],
        "raw-ret",
        "RAW-RET-LOT-1",
        package_weight="10.000",
        package_count=1,
    )
    raw_issue = client.post(
        "/api/issues",
        json=issue_payload(raw["id"], "raw-ret-issue", "4.000"),
        headers=admin_headers,
    )
    assert raw_issue.status_code == 201, raw_issue.text
    raw_rejected = client.post(
        f"/api/issues/{raw_issue.json()['id']}/return",
        json={"request_id": "raw-ret-manual", "return_weight": "5.000"},
        headers=admin_headers,
    )
    assert raw_rejected.status_code == 400
    assert "原料退料数量由系统计算，不可手改" in raw_rejected.json()["detail"]




def test_packaging_return_quantity_can_be_corrected_with_replay(
    client, admin_headers, material_factory
):
    packaging = material_factory(
        code="PKG-EDIT-RET", name="包材更正退料量", material_category="PACKAGING"
    )
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            packaging["id"],
            "pkg-edit-ret-inbound",
            "PKG-EDIT-RET-LOT",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "pkg-edit-ret-sample",
            "package_id": inbound_body["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    issue = client.post(
        "/api/issues",
        json=issue_payload(packaging["id"], "pkg-edit-ret-issue", "2.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()
    assert issue_body["expected_return_weight"] == "8.000"
    returned = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={"request_id": "pkg-edit-ret-return", "return_weight": "7.000"},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    return_order = returned.json()["return_order"]

    edit_url = f"/api/returns/{return_order['id']}"
    edited = client.patch(
        edit_url,
        json={
            "request_id": "pkg-edit-ret-qty-1",
            "reason": "录入错误",
            "return_weight": "5.000",
        },
        headers=admin_headers,
    )
    assert edited.status_code == 200, edited.text
    edited_body = edited.json()
    assert edited_body["returned_weight"] == "5.000"
    assert edited_body["return_order"]["return_weight"] == "5.000"
    assert edited_body["return_order"]["returned_package"]["current_weight"] == "5.000"
    ledger = client.get(
        "/api/ledger",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in ledger] == [
        "INBOUND",
        "ISSUE",
        "RETURN",
    ]
    assert [entry["balance_weight"] for entry in ledger] == ["10.000", "0.000", "5.000"]

    too_large = client.patch(
        edit_url,
        json={
            "request_id": "pkg-edit-ret-qty-large",
            "reason": "超过理论退料量",
            "return_weight": "9.000",
        },
        headers=admin_headers,
    )
    assert too_large.status_code == 400
    assert "退料数量不能高于理论退料数量" in too_large.json()["detail"]

    non_integer = client.patch(
        edit_url,
        json={
            "request_id": "pkg-edit-ret-qty-decimal",
            "reason": "非整数",
            "return_weight": "5.500",
        },
        headers=admin_headers,
    )
    assert non_integer.status_code == 400
    assert "包材退料数量必须为整数" in non_integer.json()["detail"]

    to_theoretical = client.patch(
        edit_url,
        json={
            "request_id": "pkg-edit-ret-qty-2",
            "reason": "按理论退料量更正",
            "return_weight": "8.000",
        },
        headers=admin_headers,
    )
    assert to_theoretical.status_code == 200, to_theoretical.text
    assert to_theoretical.json()["returned_weight"] == "8.000"
    assert (
        to_theoretical.json()["return_order"]["returned_package"]["current_weight"]
        == "8.000"
    )
    ledger_after = client.get(
        "/api/ledger",
        params={"material_id": packaging["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["balance_weight"] for entry in ledger_after] == [
        "10.000",
        "0.000",
        "8.000",
    ]
