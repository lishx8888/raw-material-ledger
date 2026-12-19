from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.models import (
    InventoryPackage,
    InventoryTransaction,
    PackageStatus,
    TransactionType,
)
from tests.issue_helpers import issue_payload
from tests.test_inbounds import make_inbound_payload


TZ = ZoneInfo("Asia/Shanghai")


def ago(**kwargs) -> str:
    return (datetime.now(TZ) - timedelta(**kwargs)).isoformat()


def make_sampled(
    client,
    headers,
    material_id: int,
    prefix: str,
    lot_number: str,
    **overrides,
):
    response = client.post(
        "/api/inbounds",
        json=make_inbound_payload(material_id, f"{prefix}-in", lot_number, **overrides),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    sampled = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json={
            "request_id": f"{prefix}-sample",
            "package_id": body["packages"][0]["id"],
        },
        headers=headers,
    )
    assert sampled.status_code == 200, sampled.text
    return sampled.json()


def transaction_version_count(db, request_id: str, kind: TransactionType) -> int:
    return db.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.request_id == request_id,
            InventoryTransaction.transaction_type == kind,
        )
    )


def test_same_name_materials_issue_cross_code_and_group_statistics(
    client, admin_headers, material_factory, db_session
):
    full = material_factory(
        code="GRP-FULL",
        name="同名领用原料",
        material_type="FULL_PACKAGE",
        default_package_weight="165.000",
    )
    bulk = material_factory(
        code="GRP-BULK",
        name="同名领用原料",
        material_type="BULK",
    )

    full_lot = make_sampled(
        client,
        admin_headers,
        full["id"],
        "grp-full",
        "LOT-GRP-FULL",
        package_weight="165.000",
        package_count=1,
        received_at=ago(hours=10),
    )
    # 先用完 165kg 整包
    first = client.post(
        "/api/issues",
        json=issue_payload(full["id"], "grp-first-issue", "164.940"),
        headers=admin_headers,
    )
    assert first.status_code == 201, first.text
    first_body = first.json()
    assert first_body["actual_weight"] == "164.940"
    assert first_body["expected_return_weight"] == "0.000"
    assert first_body["packages"][0]["material_code"] == "GRP-FULL"
    assert first_body["packages"][0]["packaging_mode"] == "BULK"
    assert first_body["packages"][0]["package_weight"] == "165.000"

    bulk_lot = make_sampled(
        client,
        admin_headers,
        bulk["id"],
        "grp-bulk",
        "LOT-GRP-BULK",
        package_weight="50.000",
        package_count=1,
        received_at=ago(hours=2),
    )
    # 同名整包用完后再领，自动选择同名散装 50kg 的一整包
    preview = client.post(
        "/api/issues/preview",
        json={"material_id": bulk["id"], "requested_weight": "49.000"},
        headers=admin_headers,
    )
    assert preview.status_code == 200, preview.text
    preview_body = preview.json()
    assert preview_body["can_issue"] is True
    assert [item["material_id"] for item in preview_body["packages"]] == [bulk["id"]]
    assert preview_body["packages"][0]["material_code"] == "GRP-BULK"
    assert preview_body["packages"][0]["packaging_mode"] == "BULK"
    assert preview_body["packages"][0]["package_weight"] == "50.000"
    assert preview_body["packages"][0]["issue_weight"] == "49.940"

    second = client.post(
        "/api/issues",
        json=issue_payload(full["id"], "grp-second-issue", "49.000"),
        headers=admin_headers,
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["actual_weight"] == "49.940"
    assert second_body["expected_return_weight"] == "0.940"
    # 领用单仍归属所选原料编码，但明细记录实际选中的同名原料编码
    assert second_body["material"]["code"] == "GRP-FULL"
    assert second_body["packages"][0]["lot_id"] == bulk_lot["lot_id"]
    assert second_body["packages"][0]["material_id"] == bulk["id"]
    assert second_body["packages"][0]["material_code"] == "GRP-BULK"
    assert second_body["packages"][0]["packaging_mode"] == "BULK"
    assert second_body["packages"][0]["package_weight"] == "50.000"
    assert second_body["packages"][0]["weight"] == "49.940"

    # 先前的领用重放后保持单一版本
    assert transaction_version_count(db_session, "grp-first-issue", TransactionType.ISSUE) == 1
    assert transaction_version_count(db_session, "grp-second-issue", TransactionType.ISSUE) == 1

    # 库存按名称统一统计：两种编码合并为一行
    grouped = client.get(
        "/api/stocks/summary",
        params={"material_id": bulk["id"], "group_by": "name"},
        headers=admin_headers,
    )
    assert grouped.status_code == 200, grouped.text
    grouped_body = grouped.json()
    assert len(grouped_body) == 1
    row = grouped_body[0]
    assert row["material"]["code"] == "GRP-FULL"
    assert [item["code"] for item in row["members"]] == ["GRP-FULL", "GRP-BULK"]
    assert row["available_weight"] == "0.000"
    assert row["issued_unreturned_weight"] == "49.940"
    assert row["total_weight"] == "49.940"

    lots = client.get(
        "/api/stocks/lots",
        params={"material_name": "同名领用原料"},
        headers=admin_headers,
    )
    assert lots.status_code == 200, lots.text
    assert [item["id"] for item in lots.json()] == [bulk_lot["lot_id"], full_lot["lot_id"]]

    packages = client.get(
        "/api/stocks/packages",
        params={"material_name": "同名领用原料", "status": "ISSUED"},
        headers=admin_headers,
    )
    assert packages.status_code == 200, packages.text
    assert [item["material"]["code"] for item in packages.json()] == ["GRP-BULK"]

    # 领用列表按名称组展开筛选
    issues = client.get(
        "/api/issues",
        params={"material_id": bulk["id"]},
        headers=admin_headers,
    )
    assert issues.status_code == 200, issues.text
    assert {item["request_id"] for item in issues.json()} == {
        "grp-first-issue",
        "grp-second-issue",
    }

    # 退料写回跨编码领用最后消耗的散装包装
    returned = client.post(
        f"/api/issues/{second_body['id']}/return",
        json={"request_id": "grp-second-return"},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    returned_body = returned.json()
    assert returned_body["return_order"]["return_weight"] == "0.940"
    assert returned_body["return_order"]["returned_package"]["id"] == second_body["packages"][0]["package_id"]
    assert returned_body["return_order"]["material"]["code"] == "GRP-FULL"
    package = db_session.get(InventoryPackage, second_body["packages"][0]["package_id"])
    assert package.status == PackageStatus.AVAILABLE
    assert package.current_weight == Decimal("0.940")
    assert transaction_version_count(db_session, "grp-second-issue", TransactionType.ISSUE) == 1
    assert transaction_version_count(db_session, "grp-second-return", TransactionType.RETURN) == 1

    grouped_after = client.get(
        "/api/stocks/summary",
        params={"material_id": full["id"], "group_by": "name"},
        headers=admin_headers,
    ).json()
    assert len(grouped_after) == 1
    assert grouped_after[0]["available_weight"] == "0.940"
    assert grouped_after[0]["issued_unreturned_weight"] == "0.000"
    assert grouped_after[0]["total_weight"] == "0.940"

    returns = client.get(
        "/api/returns",
        params={"material_id": bulk["id"]},
        headers=admin_headers,
    )
    assert returns.status_code == 200, returns.text
    assert [item["request_id"] for item in returns.json()] == ["grp-second-return"]

    ledger = client.get(
        "/api/ledger",
        params={"material_id": bulk["id"]},
        headers=admin_headers,
    )
    assert ledger.status_code == 200, ledger.text
    ledger_rows = ledger.json()
    assert any(item["request_id"] == "grp-first-issue" for item in ledger_rows)
    assert any(item["request_id"] == "grp-second-return" for item in ledger_rows)
    assert {item["material"]["name"] for item in ledger_rows} == {"同名领用原料"}


def test_same_name_preview_and_creation_pick_same_packages(
    client, admin_headers, material_factory
):
    full = material_factory(
        code="GRP-PREVIEW-F",
        name="同名预览原料",
        material_type="FULL_PACKAGE",
        default_package_weight="165.000",
    )
    bulk = material_factory(
        code="GRP-PREVIEW-B",
        name="同名预览原料",
        material_type="BULK",
    )
    full_lot = make_sampled(
        client,
        admin_headers,
        full["id"],
        "grp-preview-full",
        "LOT-GRP-PREVIEW-FULL",
        package_weight="165.000",
        package_count=1,
        expiry_date=(datetime.now(TZ).date() + timedelta(days=60)).isoformat(),
        received_at=ago(hours=10),
    )
    bulk_lot = make_sampled(
        client,
        admin_headers,
        bulk["id"],
        "grp-preview-bulk",
        "LOT-GRP-PREVIEW-BULK",
        package_weight="50.000",
        package_count=1,
        received_at=ago(hours=2),
    )

    previews = []
    for material_id in (full["id"], bulk["id"]):
        response = client.post(
            "/api/issues/preview",
            json={"material_id": material_id, "requested_weight": "200.000"},
            headers=admin_headers,
        )
        assert response.status_code == 200, response.text
        previews.append(response.json())
    for preview in previews:
        assert [item["lot_id"] for item in preview["packages"]] == [
            full_lot["lot_id"],
            bulk_lot["lot_id"],
        ]
        assert [item["material_code"] for item in preview["packages"]] == [
            "GRP-PREVIEW-F",
            "GRP-PREVIEW-B",
        ]
        assert preview["actual_weight"] == "214.880"
        assert preview["expected_return_weight"] == "14.880"

    created = client.post(
        "/api/issues",
        json=issue_payload(full["id"], "grp-preview-issue", "200.000"),
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["actual_weight"] == previews[0]["actual_weight"]
    assert body["expected_return_weight"] == previews[0]["expected_return_weight"]
    assert [item["lot_id"] for item in body["packages"]] == [
        item["lot_id"] for item in previews[0]["packages"]
    ]
    assert [item["weight"] for item in body["packages"]] == [
        item["issue_weight"] for item in previews[0]["packages"]
    ]


def test_material_name_change_blocked_when_lots_or_orders_exist(
    client, admin_headers, material_factory
):
    material = material_factory(code="GRP-RENAME", name="改名原料")
    make_sampled(
        client,
        admin_headers,
        material["id"],
        "grp-rename",
        "LOT-GRP-RENAME",
        package_weight="165.000",
        package_count=1,
        received_at=ago(hours=1),
    )
    denied = client.patch(
        f"/api/materials/{material['id']}",
        json={"name": "无法直接改名"},
        headers=admin_headers,
    )
    assert denied.status_code == 409
    assert "不能修改名称" in denied.json()["detail"]
    detail_ok = client.get(
        "/api/materials", params={"keyword": "GRP-RENAME"}, headers=admin_headers
    )
    assert detail_ok.status_code == 200
    assert detail_ok.json()[0]["name"] == "改名原料"
