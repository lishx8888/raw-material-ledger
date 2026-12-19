from datetime import date

from sqlalchemy import func, select

from app.models import InventoryTransaction, TransactionType
from tests.issue_helpers import create_sampled_lot, issue_payload


def test_ledger_filters_multilot_material_display_name_and_csv(
    client, admin_headers, material_factory, db_session
):
    first_material = material_factory(code="LEDGER-M1")
    second_material = material_factory(code="LEDGER-M2", material_type="BULK")
    first = create_sampled_lot(
        client,
        admin_headers,
        first_material["id"],
        "ledger-a",
        "LOT-LEDGER-A",
        expiry_days=10,
    )
    second = create_sampled_lot(
        client,
        admin_headers,
        first_material["id"],
        "ledger-b",
        "LOT-LEDGER-B",
        package_weight="165.060",
        expiry_days=20,
    )
    create_sampled_lot(
        client,
        admin_headers,
        second_material["id"],
        "ledger-other",
        "LOT-LEDGER-OTHER",
        actual_weight="8.000",
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(first_material["id"], "ledger-issue", "224.000"),
        headers=admin_headers,
    ).json()

    default_ledger = client.get(
        "/api/ledger",
        params={
            "material_id": first_material["id"],
            "action_type": "ISSUE",
            "lot_number": "LEDGER-B",
            "operator_name": "测试管理员",
            "order_no": issue["order_no"],
            "date_from": str(date.today()),
            "date_to": str(date.today()),
        },
        headers=admin_headers,
    )
    assert default_ledger.status_code == 200, default_ledger.text
    assert len(default_ledger.json()) == 1
    entry = default_ledger.json()[0]
    assert entry["material"]["id"] == first_material["id"]
    assert entry["action_name"] == "乳化领用"
    assert entry["related_order_no"] == issue["order_no"]
    assert [item["lot_id"] for item in entry["packages"]] == [
        first["lot_id"],
        second["lot_id"],
    ]

    other = client.get(
        "/api/ledger",
        params={"material_id": second_material["id"], "action_type": "ISSUE"},
        headers=admin_headers,
    ).json()
    assert other == []
    transaction = db_session.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.transaction_type == TransactionType.ISSUE
        )
    )
    assert transaction.material_id == first_material["id"]
    assert transaction.request_fingerprint is not None
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.material_id.is_(None)
        )
    ) == 0

    configured = client.patch(
        "/api/configs/issue_action_name",
        json={"value": "生产领用"},
        headers=admin_headers,
    )
    assert configured.status_code == 200
    updated = client.get(
        "/api/ledger",
        params={"material_id": first_material["id"], "action_type": "ISSUE"},
        headers=admin_headers,
    ).json()[0]
    assert updated["action_name"] == "生产领用"

    exported = client.get(
        "/api/ledger/export",
        params={"material_id": first_material["id"], "action_type": "ISSUE"},
        headers=admin_headers,
    )
    assert exported.status_code == 200
    assert exported.content.startswith(b"\xef\xbb\xbf")
    text = exported.content.decode("utf-8-sig")
    assert "生产领用" in text
    assert "LEDGER-M1" in text
    assert issue["order_no"] in text
    assert "LOT-LEDGER-A" in text and "LOT-LEDGER-B" in text
    assert exported.headers["x-export-row-count"] == "1"
    assert exported.headers["x-export-truncated"] == "false"


def test_config_defaults_permissions_validation_and_history_isolation(
    client, admin_headers, role_headers, material_factory, db_session
):
    from app.models import SampleRecord

    material = material_factory(code="CONFIG-HISTORY", material_type="BULK")
    sampled = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "config-history",
        "LOT-CONFIG-HISTORY",
        actual_weight="8.000",
    )
    configs = client.get("/api/configs", headers=role_headers["viewer"])
    assert configs.status_code == 200
    values = {item["key"]: item for item in configs.json()}
    assert values["issue_action_name"]["value"] == "乳化领用"
    assert values["sample_weight_kg"]["value"] == "0.060"
    assert values["expiry_warning_days"]["value"] == "30"
    assert all(not item["is_configured"] for item in configs.json())

    denied = client.patch(
        "/api/configs/sample_weight_kg",
        json={"value": "0.020"},
        headers=role_headers["viewer"],
    )
    assert denied.status_code == 403
    for value in ("0", "-1", "0.0001", "abc"):
        invalid = client.patch(
            "/api/configs/sample_weight_kg",
            json={"value": value},
            headers=admin_headers,
        )
        assert invalid.status_code == 400
    invalid_days = client.patch(
        "/api/configs/expiry_warning_days",
        json={"value": "30.5"},
        headers=admin_headers,
    )
    assert invalid_days.status_code == 400
    unknown = client.patch(
        "/api/configs/unknown", json={"value": "x"}, headers=admin_headers
    )
    assert unknown.status_code == 400

    changed = client.patch(
        "/api/configs/sample_weight_kg",
        json={"value": "0.020"},
        headers=admin_headers,
    )
    assert changed.status_code == 200
    assert changed.json()["value"] == "0.020"
    assert changed.json()["default_value"] == "0.060"
    assert changed.json()["is_configured"] is True
    sample = db_session.scalar(
        select(SampleRecord).where(SampleRecord.lot_id == sampled["lot_id"])
    )
    assert str(sample.sample_weight) == "0.060"
