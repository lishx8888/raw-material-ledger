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


def test_ledger_groups_same_name_materials_and_exports_in_same_order(
    client, admin_headers, material_factory
):
    import csv
    import io
    from datetime import datetime

    shared_full = material_factory(
        code="LEDGER-GY-FULL", name="台账同名原料", material_type="FULL_PACKAGE"
    )
    shared_bulk = material_factory(
        code="LEDGER-GY0", name="台账同名原料", material_type="BULK"
    )
    other = material_factory(
        code="LEDGER-OTHER", name="台账其他原料", material_type="BULK"
    )
    create_sampled_lot(
        client,
        admin_headers,
        shared_full["id"],
        "ledger-group-full",
        "LOT-GROUP-FULL",
        package_weight="50.000",
    )
    create_sampled_lot(
        client,
        admin_headers,
        other["id"],
        "ledger-group-other",
        "LOT-GROUP-OTHER",
        actual_weight="8.000",
    )
    create_sampled_lot(
        client,
        admin_headers,
        shared_bulk["id"],
        "ledger-group-bulk",
        "LOT-GROUP-BULK",
        actual_weight="8.000",
    )

    entries = client.get("/api/ledger", headers=admin_headers).json()
    assert len(entries) == 6
    names = [entry["material"]["name"] for entry in entries]
    blocks = [name for index, name in enumerate(names) if index == 0 or names[index - 1] != name]
    assert len(blocks) == 2
    assert set(blocks) == {"台账同名原料", "台账其他原料"}
    shared_entries = [
        entry for entry in entries if entry["material"]["name"] == "台账同名原料"
    ]
    shared_ids = [entry["material"]["id"] for entry in shared_entries]
    assert len(shared_ids) == 4
    assert shared_ids.count(shared_full["id"]) == 2
    assert shared_ids.count(shared_bulk["id"]) == 2
    occurred = [datetime.fromisoformat(entry["occurred_at"]) for entry in shared_entries]
    assert occurred == sorted(occurred)

    for selected in (shared_full, shared_bulk):
        filtered = client.get(
            "/api/ledger",
            params={"material_id": selected["id"]},
            headers=admin_headers,
        ).json()
        assert [entry["id"] for entry in filtered] == [
            entry["id"] for entry in shared_entries
        ]

    exported = client.get("/api/ledger/export", headers=admin_headers)
    assert exported.status_code == 200
    rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8-sig"))))[1:]
    assert len(rows) == 6
    exported_names = [row[4] for row in rows]
    assert exported_names == names
    assert [row[3] for row in rows if row[4] == "台账同名原料"] == [
        entry["material"]["code"] for entry in shared_entries
    ]
    exported_blocks = [
        name
        for index, name in enumerate(exported_names)
        if index == 0 or exported_names[index - 1] != name
    ]
    assert exported_blocks == blocks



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
