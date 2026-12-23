from app.models import InventoryLot
from tests.issue_helpers import issue_payload
from tests.test_inbounds import make_inbound_payload


def test_package_count_derives_packaging_mode_and_combines_issue(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="MIX-MODE")
    multi = client.post(
        "/api/inbounds",
        json=make_inbound_payload(material["id"], "mix-multi", "LOT-MIX-MULTI"),
        headers=admin_headers,
    )
    assert multi.status_code == 201, multi.text
    assert multi.json()["packaging_mode"] == "FULL_PACKAGE"
    assert multi.json()["package_count"] == 2
    assert multi.json()["package_weight"] == "165.000"

    # 包装数量为 1 视为单独包装，不再要求选择包装形态字段
    single = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "mix-single",
            "LOT-MIX-SINGLE",
            package_weight="8.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert single.status_code == 201, single.text
    body = single.json()
    assert body["packaging_mode"] == "BULK"
    assert body["material"]["id"] == material["id"]
    assert body["package_weight"] == "8.000"
    assert body["package_count"] == 1
    assert body["total_weight"] == "8.000"
    assert db_session.get(InventoryLot, body["lot_id"]).packaging_mode.value == "BULK"

    multi_sample = client.post(
        f"/api/inbounds/{multi.json()['id']}/sample",
        json={
            "request_id": "mix-multi-sample",
            "package_id": multi.json()["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert multi_sample.status_code == 200, multi_sample.text
    single_sample = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json={"request_id": "mix-single-sample", "package_id": body["packages"][0]["id"]},
        headers=admin_headers,
    )
    assert single_sample.status_code == 200, single_sample.text

    summary = client.get(
        "/api/stocks/summary",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()[0]
    # 多包批次 165 × 2 - 0.06 + 单独包装 8 - 0.06
    assert summary["available_weight"] == "337.880"
    assert summary["total_weight"] == "337.880"

    # 同一次领用可同时选择多包批次与单独包装批次
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "mix-issue", "330.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    assert issue.json()["actual_weight"] == "337.880"


def test_package_count_ignores_legacy_packaging_mode_and_validates_fields(
    client, admin_headers, material_factory
):
    material = material_factory(code="MIX-VALIDATION")

    # 即使旧请求仍传 packaging_mode，也按包装数量推导：1 包视为单独包装
    single = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "mix-legacy-single",
            "LOT-LEGACY-SINGLE",
            packaging_mode="FULL_PACKAGE",
            package_weight="8.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert single.status_code == 201, single.text
    assert single.json()["packaging_mode"] == "BULK"

    # 2 包视为整包装，与旧 packaging_mode 字段无关
    multi = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "mix-legacy-multi",
            "LOT-LEGACY-MULTI",
            packaging_mode="BULK",
            package_weight="8.000",
            package_count=2,
        ),
        headers=admin_headers,
    )
    assert multi.status_code == 201, multi.text
    assert multi.json()["packaging_mode"] == "FULL_PACKAGE"
    assert multi.json()["package_count"] == 2
    assert multi.json()["total_weight"] == "16.000"

    # 只给规格不给数量、或混用旧 actual_weight 都拒绝
    partial = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "mix-partial",
            "LOT-PARTIAL",
            package_count=None,
        ),
        headers=admin_headers,
    )
    assert partial.status_code in (400, 422)
    mixed = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "mix-mixed",
            "LOT-MIXED",
            actual_weight="8.000",
        ),
        headers=admin_headers,
    )
    assert mixed.status_code in (400, 422)

    # 原料默认包装形态不再限制本批次登记方式
    bulk_material = material_factory(code="MIX-BULK-MATERIAL", material_type="BULK")
    full = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            bulk_material["id"],
            "mix-bulkmat-full",
            "LOT-BULKMAT-FULL",
            package_weight="165.000",
            package_count=2,
        ),
        headers=admin_headers,
    )
    assert full.status_code == 201, full.text
    assert full.json()["packaging_mode"] == "FULL_PACKAGE"
    assert full.json()["package_count"] == 2


def test_inbound_edit_updates_package_count_and_derives_mode(
    client, admin_headers, material_factory
):
    material = material_factory(code="MIX-EDIT")
    created = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "mix-edit-in",
            "LOT-MIX-EDIT",
            package_weight="8.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    inbound_id = created.json()["id"]
    assert created.json()["packaging_mode"] == "BULK"

    corrected = client.patch(
        f"/api/inbounds/{inbound_id}",
        json={
            "request_id": "mix-edit-two",
            "reason": "录入错误",
            "package_weight": "9.500",
            "package_count": 2,
        },
        headers=admin_headers,
    )
    assert corrected.status_code == 200, corrected.text
    body = corrected.json()
    assert body["package_weight"] == "9.500"
    assert body["package_count"] == 2
    assert body["packaging_mode"] == "FULL_PACKAGE"
    assert body["total_weight"] == "19.000"

    back_to_single = client.patch(
        f"/api/inbounds/{inbound_id}",
        json={
            "request_id": "mix-edit-single",
            "reason": "录入错误",
            "package_count": 1,
        },
        headers=admin_headers,
    )
    assert back_to_single.status_code == 200, back_to_single.text
    single_body = back_to_single.json()
    assert single_body["package_count"] == 1
    assert single_body["packaging_mode"] == "BULK"
    assert single_body["package_weight"] == "9.500"
    assert single_body["total_weight"] == "9.500"
