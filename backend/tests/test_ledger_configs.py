import csv
import io
import urllib.parse
from datetime import date, timedelta

from sqlalchemy import func, select

from app.models import InventoryTransaction, TransactionType
from tests.issue_helpers import create_sampled_lot, issue_payload
from tests.test_inbounds import make_inbound_payload


def test_ledger_material_scope_filters_list_latest_and_csv(
    client, admin_headers, material_factory
):
    raw = material_factory(code="SCOPE-RAW", name="台账范围原料")
    inner = material_factory(
        code="SCOPE-INNER",
        name="台账范围内包材",
        material_category="PACKAGING",
        packaging_kind="INNER",
    )
    outer = material_factory(
        code="SCOPE-OUTER",
        name="台账范围外包材",
        material_category="PACKAGING",
        packaging_kind="OUTER",
    )
    expiry = str(date.today() + timedelta(days=30))
    for material, req, lot, weight, received_at in (
        (raw, "scope-raw", "SCOPE-LOT-RAW", "10.000", "2026-12-18T09:00:00+08:00"),
        (inner, "scope-inner", "SCOPE-LOT-INNER", "20.000", "2026-12-18T10:00:00+08:00"),
        (outer, "scope-outer", "SCOPE-LOT-OUTER", "30.000", "2026-12-18T11:00:00+08:00"),
    ):
        created = client.post(
            "/api/inbounds",
            json=make_inbound_payload(
                material["id"],
                req,
                lot,
                package_weight=weight,
                package_count=1,
                received_at=received_at,
                expiry_date=expiry,
            ),
            headers=admin_headers,
        )
        assert created.status_code == 201, created.text

    expectations = (
        ("RAW", "原料", raw["id"], "SCOPE-LOT-RAW"),
        ("INNER", "内包材", inner["id"], "SCOPE-LOT-INNER"),
        ("OUTER", "外包材", outer["id"], "SCOPE-LOT-OUTER"),
    )
    for scope, scope_label, material_id, lot_number in expectations:
        entries = client.get(
            "/api/ledger", params={"material_scope": scope}, headers=admin_headers
        )
        assert entries.status_code == 200, entries.text
        body = entries.json()
        assert len(body) == 1
        assert body[0]["material"]["id"] == material_id
        assert body[0]["material"]["code"] == lot_number.replace("SCOPE-LOT-", "SCOPE-")

        latest = client.get(
            "/api/ledger/latest-material",
            params={"material_scope": scope},
            headers=admin_headers,
        )
        assert latest.status_code == 200, latest.text
        assert latest.json()["material_id"] == material_id

        exported = client.get(
            "/api/ledger/export",
            params={"material_scope": scope},
            headers=admin_headers,
        )
        assert exported.status_code == 200
        rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8-sig"))))
        assert len(rows) == 2
        assert rows[1][-1] == lot_number.replace("SCOPE-LOT-", "SCOPE-")
        disposition = exported.headers["content-disposition"]
        encoded = disposition.split("filename*=UTF-8''", 1)[1]
        decoded_filename = urllib.parse.unquote(encoded)
        assert f"库存台账_{scope_label}" in decoded_filename
        assert decoded_filename.endswith(".csv")

    material_export = client.get(
        "/api/ledger/export",
        params={"material_id": inner["id"]},
        headers=admin_headers,
    )
    assert material_export.status_code == 200
    disposition = material_export.headers["content-disposition"]
    decoded_material_filename = urllib.parse.unquote(
        disposition.split("filename*=UTF-8''", 1)[1]
    )
    assert "库存台账_内包材_台账范围内包材_SCOPE-INNER_" in decoded_material_filename

    latest_all = client.get("/api/ledger/latest-material", headers=admin_headers)
    assert latest_all.status_code == 200
    assert latest_all.json()["material_id"] == outer["id"]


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
    assert entry["action_name"] == "领料"
    assert entry["related_order_no"] == issue["order_no"]
    assert [item["lot_id"] for item in entry["packages"]] == [
        first["lot_id"],
        second["lot_id"],
    ]
    assert entry["balance_weight"] == "0.000"
    assert [line["lot_number"] for line in entry["lot_lines"]] == ["LOT-LEDGER-B"]
    assert [line["weight"] for line in entry["lot_lines"]] == ["165.000"]
    assert [line["balance_weight"] for line in entry["lot_lines"]] == ["0.000"]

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
    exported_rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert exported_rows[0] == [
        "入库时间",
        "入库数量 kg",
        "出库时间",
        "出库数量 kg",
        "库存剩余 kg",
        "操作者",
        "备注",
        "批号",
        "原料名称",
    ]
    assert [line["lot_number"] for line in updated["lot_lines"]] == [
        "LOT-LEDGER-A",
        "LOT-LEDGER-B",
    ]
    assert [line["weight"] for line in updated["lot_lines"]] == ["164.940", "165.000"]
    assert [line["balance_weight"] for line in updated["lot_lines"]] == [
        "0.000",
        "0.000",
    ]
    assert len(exported_rows) == 3
    assert exported_rows[1] == [
        "",
        "",
        date.today().strftime("%Y/%m/%d"),
        "164.940",
        "0.000",
        "测试管理员",
        "生产领用",
        "LOT-LEDGER-A",
        "LEDGER-M1原料",
    ]
    assert exported_rows[2] == [
        "",
        "",
        date.today().strftime("%Y/%m/%d"),
        "165.000",
        "0.000",
        "测试管理员",
        "生产领用",
        "LOT-LEDGER-B",
        "LEDGER-M1原料",
    ]
    assert exported.headers["x-export-row-count"] == "2"
    assert exported.headers["x-export-truncated"] == "false"

    cross_lot = client.get(
        "/api/ledger",
        params={"lot_number": "LEDGER-B", "action_type": "ISSUE"},
        headers=admin_headers,
    )
    assert cross_lot.status_code == 200
    cross_entries = cross_lot.json()
    assert len(cross_entries) == 1
    assert cross_entries[0]["material"]["id"] == first_material["id"]
    assert [line["lot_number"] for line in cross_entries[0]["lot_lines"]] == [
        "LOT-LEDGER-B"
    ]

    lot_a_export = client.get(
        "/api/ledger/export",
        params={
            "material_id": first_material["id"],
            "action_type": "ISSUE",
            "lot_number": "LEDGER-A",
        },
        headers=admin_headers,
    )
    lot_a_rows = list(
        csv.reader(io.StringIO(lot_a_export.content.decode("utf-8-sig")))
    )[1:]
    assert len(lot_a_rows) == 1
    assert lot_a_rows[0][7] == "LOT-LEDGER-A"
    assert lot_a_rows[0][3] == "164.940"
    assert lot_a_rows[0][4] == "0.000"
    assert lot_a_export.headers["x-export-row-count"] == "1"

    full_export = client.get(
        "/api/ledger/export",
        params={"material_id": first_material["id"]},
        headers=admin_headers,
    )
    full_rows = list(
        csv.reader(io.StringIO(full_export.content.decode("utf-8-sig")))
    )[1:]
    assert [row[7] for row in full_rows] == [
        "LOT-LEDGER-A",
        "LOT-LEDGER-A",
        "LOT-LEDGER-A",
        "LOT-LEDGER-B",
        "LOT-LEDGER-B",
        "LOT-LEDGER-B",
    ]
    assert [(row[1], row[3], row[4], row[6]) for row in full_rows] == [
        ("165.000", "", "165.000", "入库"),
        ("", "0.060", "164.940", "取样"),
        ("", "164.940", "0.000", "生产领用"),
        ("165.060", "", "165.060", "入库"),
        ("", "0.060", "165.000", "取样"),
        ("", "165.000", "0.000", "生产领用"),
    ]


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
    csv_rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert csv_rows[0] == [
        "入库时间",
        "入库数量 kg",
        "出库时间",
        "出库数量 kg",
        "库存剩余 kg",
        "操作者",
        "备注",
        "批号",
        "原料名称",
        "原料编码",
    ]
    rows = csv_rows[1:]
    assert len(rows) == 6
    assert [
        (row[9], row[8], row[1], row[3], row[4], row[6], row[7]) for row in rows
    ] == [
        ("LEDGER-OTHER", "台账其他原料", "8.000", "", "8.000", "入库", "LOT-GROUP-OTHER"),
        ("LEDGER-OTHER", "台账其他原料", "", "0.060", "7.940", "取样", "LOT-GROUP-OTHER"),
        ("LEDGER-GY-FULL", "台账同名原料", "50.000", "", "50.000", "入库", "LOT-GROUP-FULL"),
        ("LEDGER-GY-FULL", "台账同名原料", "", "0.060", "49.940", "取样", "LOT-GROUP-FULL"),
        ("LEDGER-GY0", "台账同名原料", "8.000", "", "8.000", "入库", "LOT-GROUP-BULK"),
        ("LEDGER-GY0", "台账同名原料", "", "0.060", "7.940", "取样", "LOT-GROUP-BULK"),
    ]
    balances_by_lot: dict[str, dict[str, str]] = {}
    for entry in shared_entries:
        line = entry["lot_lines"][0]
        balances_by_lot.setdefault(line["lot_number"], {})[
            entry["transaction_type"]
        ] = line["balance_weight"]
    assert balances_by_lot["LOT-GROUP-FULL"] == {
        "INBOUND": "50.000",
        "SAMPLE": "49.940",
    }
    assert balances_by_lot["LOT-GROUP-BULK"] == {
        "INBOUND": "8.000",
        "SAMPLE": "7.940",
    }



def test_ledger_single_material_running_balance_latest_material_and_csv_columns(
    client, admin_headers, material_factory
):
    assert client.get("/api/ledger/latest-material", headers=admin_headers).json() is None

    material = material_factory(code="LEDGER-RUN", name="台账结存原料", material_type="BULK")
    other = material_factory(code="LEDGER-LATEST", name="台账最新原料", material_type="BULK")
    day1 = (date.today() - timedelta(days=10)).isoformat()
    day2 = (date.today() - timedelta(days=9)).isoformat()
    day3 = (date.today() - timedelta(days=8)).isoformat()

    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "run-inbound",
            "LOT-RUN-1",
            received_at=f"{day1}T09:00:00+08:00",
            package_weight="22.000",
            package_count=1,
            operator_name="林东东",
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "run-sample",
            "package_id": inbound_body["packages"][0]["id"],
            "sampled_at": f"{day1}T10:00:00+08:00",
            "operator_name": "代闯",
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    issue = client.post(
        "/api/issues",
        json=issue_payload(
            material["id"],
            "run-issue",
            "0.100",
            issued_at=f"{day2}T10:00:00+08:00",
            operator_name="闫圣林",
        ),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    returned = client.post(
        f"/api/issues/{issue.json()['id']}/return",
        json={
            "request_id": "run-return",
            "returned_at": f"{day3}T09:00:00+08:00",
            "operator_name": "林东东",
        },
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text

    latest_other = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            other["id"],
            "latest-other",
            "LOT-LATEST-1",
            received_at=f"{day3}T12:00:00+08:00",
            package_weight="5.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert latest_other.status_code == 201, latest_other.text
    latest = client.get("/api/ledger/latest-material", headers=admin_headers)
    assert latest.status_code == 200, latest.text
    latest_body = latest.json()
    assert latest_body["material_id"] == other["id"]
    assert latest_body["material_name"] == "台账最新原料"
    assert latest_body["material_code"] == "LEDGER-LATEST"

    ledger = client.get(
        "/api/ledger",
        params={"material_id": material["id"], "limit": 1000},
        headers=admin_headers,
    )
    assert ledger.status_code == 200, ledger.text
    entries = ledger.json()
    assert [entry["transaction_type"] for entry in entries] == [
        "INBOUND",
        "SAMPLE",
        "ISSUE",
        "RETURN",
    ]
    assert [entry["balance_weight"] for entry in entries] == [
        "22.000",
        "21.940",
        "0.000",
        "21.840",
    ]
    assert [entry["operator_name"] for entry in entries] == [
        "林东东",
        "代闯",
        "闫圣林",
        "林东东",
    ]

    # 动作筛选不影响逐笔库存剩余：仍显示该笔发生后的真实余额。
    filtered_issue = client.get(
        "/api/ledger",
        params={"material_id": material["id"], "action_type": "ISSUE"},
        headers=admin_headers,
    ).json()
    assert len(filtered_issue) == 1
    assert filtered_issue[0]["balance_weight"] == "0.000"

    exported = client.get(
        "/api/ledger/export",
        params={"material_id": material["id"]},
        headers=admin_headers,
    )
    assert exported.status_code == 200
    rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8-sig"))))
    assert rows[0] == [
        "入库时间",
        "入库数量 kg",
        "出库时间",
        "出库数量 kg",
        "库存剩余 kg",
        "操作者",
        "备注",
        "批号",
        "原料名称",
    ]
    assert rows[1:] == [
        [day1.replace("-", "/"), "22.000", "", "", "22.000", "林东东", "入库", "LOT-RUN-1", "台账结存原料"],
        ["", "", day1.replace("-", "/"), "0.060", "21.940", "代闯", "取样", "LOT-RUN-1", "台账结存原料"],
        ["", "", day2.replace("-", "/"), "21.940", "0.000", "闫圣林", "领料", "LOT-RUN-1", "台账结存原料"],
        [day3.replace("-", "/"), "21.840", "", "", "21.840", "林东东", "退料", "LOT-RUN-1", "台账结存原料"],
    ]
    assert exported.headers["x-export-row-count"] == "4"

    filtered_export = client.get(
        "/api/ledger/export",
        params={"material_id": material["id"], "action_type": "ISSUE"},
        headers=admin_headers,
    )
    filtered_rows = list(csv.reader(io.StringIO(filtered_export.content.decode("utf-8-sig"))))
    assert filtered_rows[1] == [
        "", "", day2.replace("-", "/"), "21.940", "0.000", "闫圣林", "领料", "LOT-RUN-1", "台账结存原料"
    ]


def test_ledger_equal_timestamp_orders_inbound_before_sample(
    client, admin_headers, material_factory
):
    material = material_factory(code="LEDGER-SAME-TIME", name="同秒顺序原料", material_type="BULK")
    timestamp = f"{(date.today() - timedelta(days=3)).isoformat()}T09:00:00+08:00"
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "same-time-inbound",
            "LOT-SAME-TIME",
            received_at=timestamp,
            package_weight="10.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    sampled = client.post(
        f"/api/inbounds/{inbound.json()['id']}/sample",
        json={
            "request_id": "same-time-sample",
            "package_id": inbound.json()["packages"][0]["id"],
            "sampled_at": timestamp,
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    entries = client.get(
        "/api/ledger",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()
    assert [entry["transaction_type"] for entry in entries] == ["INBOUND", "SAMPLE"]
    assert [entry["lot_lines"][0]["balance_weight"] for entry in entries] == [
        "10.000",
        "9.940",
    ]
    exported = client.get(
        "/api/ledger/export",
        params={"material_id": material["id"]},
        headers=admin_headers,
    )
    rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8-sig"))))[1:]
    assert [row[4] for row in rows] == ["10.000", "9.940"]


def test_custom_operation_action_names_apply_to_ledger_and_csv(
    client, admin_headers, material_factory
):
    material = material_factory(code="CONFIG-ACTION-NAME", material_type="BULK")
    sampled = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "action-name",
        "LOT-ACTION-NAME",
        actual_weight="8.000",
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "action-name-issue", "1.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    returned = client.post(
        f"/api/issues/{issue.json()['id']}/return",
        json={"request_id": "action-name-return"},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text

    custom = {
        "inbound_action_name": "原料进仓",
        "sample_action_name": "质检抽样",
        "issue_action_name": "生产投料",
        "return_action_name": "余料退回",
        "expired_action_name": "过期核销",
    }
    for key, value in custom.items():
        updated = client.patch(
            f"/api/configs/{key}",
            json={"value": value},
            headers=admin_headers,
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["value"] == value
        assert updated.json()["is_configured"] is True

    invalid = client.patch(
        "/api/configs/inbound_action_name",
        json={"value": "   "},
        headers=admin_headers,
    )
    assert invalid.status_code == 400
    too_long = client.patch(
        "/api/configs/issue_action_name",
        json={"value": "名" * 101},
        headers=admin_headers,
    )
    assert too_long.status_code == 400

    entries = client.get(
        "/api/ledger",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()
    by_type = {entry["transaction_type"]: entry for entry in entries}
    assert by_type["INBOUND"]["action_name"] == "原料进仓"
    assert by_type["SAMPLE"]["action_name"] == "质检抽样"
    assert by_type["ISSUE"]["action_name"] == "生产投料"
    assert by_type["RETURN"]["action_name"] == "余料退回"

    exported = client.get(
        "/api/ledger/export",
        params={"material_id": material["id"]},
        headers=admin_headers,
    )
    rows = list(csv.reader(io.StringIO(exported.content.decode("utf-8-sig"))))[1:]
    assert [row[6] for row in rows] == [
        "原料进仓",
        "质检抽样",
        "生产投料",
        "余料退回",
    ]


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
    assert values["inbound_action_name"]["value"] == "入库"
    assert values["sample_action_name"]["value"] == "取样"
    assert values["issue_action_name"]["value"] == "领料"
    assert values["return_action_name"]["value"] == "退料"
    assert values["expired_action_name"]["value"] == "过期"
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
