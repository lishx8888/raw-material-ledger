from decimal import Decimal

from datetime import datetime

from sqlalchemy import func, select

from app.models import (
    InventoryPackage,
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    PackageStatus,
    ReturnOrder,
    TransactionType,
)
from tests.issue_helpers import create_sampled_lot, issue_payload


def test_example_one_preview_confirm_return_and_queries(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="ISSUE-EX1")
    sampled = create_sampled_lot(
        client, admin_headers, material["id"], "ex1", "LOT-EX1"
    )
    original = sampled["packages"][0]
    assert original["current_weight"] == "164.940"

    preview = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "30.000"},
        headers=admin_headers,
    )
    assert preview.status_code == 200, preview.text
    plan = preview.json()
    assert plan["total_available_weight"] == "164.940"
    assert plan["actual_weight"] == "164.940"
    assert plan["expected_return_weight"] == "134.940"
    assert plan["shortage_weight"] == "0.000"
    assert plan["can_issue"] is True

    created = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-ex1", "30.000"),
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    issue = created.json()
    created_at = datetime.fromisoformat(issue["created_at"])
    issued_at = datetime.fromisoformat(issue["issued_at"])
    assert created_at.utcoffset() is not None
    assert issued_at.utcoffset() is not None
    assert abs((issued_at - created_at).total_seconds()) < 5
    assert issue["actual_weight"] == plan["actual_weight"]
    assert issue["expected_return_weight"] == "134.940"
    assert issue["status"] == "ISSUED"
    assert issue["packages"][0]["package_id"] == plan["packages"][0]["package_id"]
    assert issue["packages"][0]["weight"] == plan["packages"][0]["issue_weight"]
    assert issue["packages"][0]["current_weight"] == "0.000"
    assert issue["packages"][0]["status"] == "ISSUED"

    issue_transaction = db_session.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.issue_order_id == issue["id"],
            InventoryTransaction.transaction_type == TransactionType.ISSUE,
        )
    )
    assert issue_transaction.quantity == Decimal("164.940")
    assert len(issue_transaction.package_details) == 1
    assert db_session.get(InventoryPackage, original["id"]).status == PackageStatus.ISSUED

    returned = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "return-ex1", "remark": "余料退回"},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    closed = returned.json()
    assert closed["status"] == "CLOSED"
    assert closed["returned_weight"] == "134.940"
    assert closed["return_order"]["lot_id"] == sampled["lot_id"]
    returned_package = closed["return_order"]["returned_package"]
    assert returned_package["id"] == original["id"]
    assert returned_package["package_no"] == original["package_no"]
    assert returned_package["initial_weight"] == "165.000"
    assert returned_package["current_weight"] == "134.940"
    assert returned_package["opened"] is True
    assert returned_package["status"] == "AVAILABLE"
    assert db_session.get(InventoryPackage, original["id"]).status == PackageStatus.AVAILABLE
    assert db_session.scalar(
        select(func.count(InventoryPackage.id)).where(
            InventoryPackage.lot_id == sampled["lot_id"]
        )
    ) == 1

    return_transaction = db_session.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.return_order_id == closed["return_order"]["id"],
            InventoryTransaction.transaction_type == TransactionType.RETURN,
        )
    )
    assert return_transaction.quantity == Decimal("134.940")
    assert return_transaction.package_details[0].package_id == returned_package["id"]

    detail = client.get(f"/api/issues/{issue['id']}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["return_order"]["id"] == closed["return_order"]["id"]
    filtered = client.get(
        "/api/issues",
        params={
            "status": "CLOSED",
            "material_id": material["id"],
            "order_no": issue["order_no"],
        },
        headers=admin_headers,
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["packages"]


def test_example_two_cross_batch_fefo_and_return_belongs_to_last_lot(
    client, admin_headers, role_headers, material_factory, db_session
):
    material = material_factory(code="ISSUE-EX2")
    first = create_sampled_lot(
        client, admin_headers, material["id"], "ex2-a", "LOT-EX2-A", expiry_days=10
    )
    second = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "ex2-b",
        "LOT-EX2-B",
        package_weight="165.060",
        expiry_days=20,
    )
    preview = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "224.000"},
        headers=role_headers["viewer"],
    ).json()
    assert preview["actual_weight"] == "329.940"
    assert preview["expected_return_weight"] == "105.940"
    assert [item["lot_id"] for item in preview["packages"]] == [
        first["lot_id"],
        second["lot_id"],
    ]

    created = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-ex2", "224.000"),
        headers=role_headers["production"],
    )
    assert created.status_code == 201, created.text
    issue = created.json()
    assert issue["actual_weight"] == "329.940"
    assert [item["lot_id"] for item in issue["packages"]] == [
        first["lot_id"],
        second["lot_id"],
    ]
    assert [item["sequence_no"] for item in issue["packages"]] == [1, 2]

    returned = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "return-ex2"},
        headers=role_headers["warehouse"],
    )
    assert returned.status_code == 200, returned.text
    body = returned.json()
    assert body["return_order"]["lot_id"] == second["lot_id"]
    assert body["return_order"]["return_weight"] == "105.940"
    returned_package = body["return_order"]["returned_package"]
    assert returned_package["id"] == second["packages"][0]["id"]
    assert returned_package["package_no"] == second["packages"][0]["package_no"]
    assert returned_package["initial_weight"] == "165.060"
    assert returned_package["current_weight"] == "105.940"
    assert db_session.get(InventoryPackage, first["packages"][0]["id"]).status == PackageStatus.EMPTY
    assert db_session.get(InventoryPackage, second["packages"][0]["id"]).status == PackageStatus.AVAILABLE

    details = db_session.scalars(
        select(InventoryTransactionPackage)
        .join(InventoryTransaction)
        .where(
            InventoryTransaction.issue_order_id == issue["id"],
            InventoryTransaction.transaction_type == TransactionType.ISSUE,
        )
        .order_by(InventoryTransactionPackage.sequence_no)
    ).all()
    assert [detail.lot_id for detail in details] == [first["lot_id"], second["lot_id"]]


def test_example_three_bulk_issue_and_return(
    client, admin_headers, material_factory
):
    material = material_factory(code="ISSUE-EX3", material_type="BULK")
    sampled = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "ex3",
        "LOT-EX3",
        actual_weight="8.000",
    )
    assert sampled["packages"][0]["current_weight"] == "7.940"
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-ex3", "4.000"),
        headers=admin_headers,
    ).json()
    assert issue["actual_weight"] == "7.940"
    assert issue["expected_return_weight"] == "3.940"
    returned = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "return-ex3"},
        headers=admin_headers,
    ).json()
    assert returned["return_order"]["return_weight"] == "3.940"
    assert returned["return_order"]["returned_package"]["id"] == sampled["packages"][0]["id"]
    assert returned["return_order"]["returned_package"]["initial_weight"] == "8.000"


def test_exact_usage_closes_without_zero_return_order(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="ISSUE-EXACT", material_type="BULK")
    sampled = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "exact",
        "LOT-EXACT",
        actual_weight="8.000",
    )
    response = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-exact", "7.940"),
        headers=admin_headers,
    )
    assert response.status_code == 201
    issue = response.json()
    assert issue["status"] == "CLOSED"
    assert issue["expected_return_weight"] == "0.000"
    assert issue["return_order"] is None
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 0
    denied = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "return-exact"},
        headers=admin_headers,
    )
    assert denied.status_code == 409
    assert db_session.get(InventoryPackage, sampled["packages"][0]["id"]).status == PackageStatus.EMPTY


def test_insufficient_stock_preview_and_confirm_leave_inventory_unchanged(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="ISSUE-SHORT")
    sampled = create_sampled_lot(
        client, admin_headers, material["id"], "short", "LOT-SHORT"
    )
    preview = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "200.000"},
        headers=admin_headers,
    )
    assert preview.status_code == 200
    assert preview.json()["can_issue"] is False
    assert preview.json()["actual_weight"] == "164.940"
    assert preview.json()["shortage_weight"] == "35.060"
    denied = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-short", "200.000"),
        headers=admin_headers,
    )
    assert denied.status_code == 409
    assert db_session.scalar(select(func.count(IssueOrder.id))) == 0
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.transaction_type == TransactionType.ISSUE
        )
    ) == 0
    package = db_session.get(InventoryPackage, sampled["packages"][0]["id"])
    assert package.current_weight == Decimal("164.940")
    assert package.status == PackageStatus.AVAILABLE


def test_fifo_precedes_expiry_and_opened_precedes_unopened(
    client, admin_headers, material_factory
):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from tests.stock_helpers import initial_stock_payload

    tz = ZoneInfo("Asia/Shanghai")

    def ago(**kwargs) -> datetime:
        return datetime.now(tz) - timedelta(**kwargs)

    material = material_factory(code="ISSUE-FIFO")
    early = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            material["id"],
            "fifo-early",
            "LOT-FIFO-EARLY",
            [
                {"weight": "120.000", "opened": True},
                {"weight": "120.000", "opened": False},
            ],
            package_weight="120.000",
            expiry_days=60,
            received_at=ago(hours=10).isoformat(),
        ),
        headers=admin_headers,
    )
    assert early.status_code == 201, early.text
    early_body = early.json()
    later = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            material["id"],
            "fifo-later",
            "LOT-FIFO-LATER",
            [{"weight": "165.000", "opened": True}],
            package_weight="165.000",
            expiry_days=10,
            received_at=ago(hours=2).isoformat(),
        ),
        headers=admin_headers,
    )
    assert later.status_code == 201, later.text
    later_body = later.json()
    preview = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "300.000"},
        headers=admin_headers,
    ).json()
    # 尽管后入库批次更近效期，仍先消耗最早入库的批次
    assert [item["lot_id"] for item in preview["packages"]] == [
        early_body["lot_id"],
        early_body["lot_id"],
        later_body["lot_id"],
    ]
    early_packages = preview["packages"][:2]
    assert early_packages[0]["opened"] is True
    assert early_packages[1]["opened"] is False
    assert early_packages[0]["issue_weight"] == "120.000"
    assert early_packages[1]["issue_weight"] == "120.000"
    assert preview["packages"][2]["issue_weight"] == "165.000"


def test_second_issue_prefers_last_returned_package_before_fifo(
    client, admin_headers, material_factory
):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from tests.stock_helpers import initial_stock_payload

    tz = ZoneInfo("Asia/Shanghai")

    def ago(**kwargs) -> datetime:
        return datetime.now(tz) - timedelta(**kwargs)

    material = material_factory(code="ISSUE-REUSE-RETURN")
    later = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            material["id"],
            "reuse-later",
            "LOT-REUSE-LATER",
            [
                {"weight": "165.000", "opened": True},
                {"weight": "165.000", "opened": False},
            ],
            package_weight="165.000",
            expiry_days=20,
            received_at=ago(hours=10).isoformat(),
        ),
        headers=admin_headers,
    ).json()
    returned_package_id = later["packages"][1]["id"]

    first = client.post(
        "/api/issues",
        json=issue_payload(
            material["id"],
            "reuse-first",
            "200.000",
            issued_at=ago(hours=8).isoformat(),
        ),
        headers=admin_headers,
    ).json()
    assert first["actual_weight"] == "330.000"
    returned = client.post(
        f"/api/issues/{first['id']}/return",
        json={"request_id": "reuse-first-return", "returned_at": ago(hours=7).isoformat()},
        headers=admin_headers,
    ).json()
    assert returned["return_order"]["returned_package"]["id"] == returned_package_id
    assert returned["return_order"]["return_weight"] == "130.000"

    client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            material["id"],
            "reuse-sooner",
            "LOT-REUSE-SOONER",
            [{"weight": "165.000", "opened": True}],
            package_weight="165.000",
            expiry_days=10,
            received_at=ago(hours=6).isoformat(),
        ),
        headers=admin_headers,
    )

    preview = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "50.000"},
        headers=admin_headers,
    ).json()
    assert [item["package_id"] for item in preview["packages"]] == [
        returned_package_id
    ]
    assert preview["actual_weight"] == "130.000"
    assert preview["expected_return_weight"] == "80.000"


def test_consecutive_issue_uses_previous_return_then_opens_next_package(
    client, admin_headers, material_factory
):
    material = material_factory(code="ISSUE-REUSE-SINGLE")
    lot = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "reuse-single",
        "LOT-REUSE-SINGLE",
        package_weight="165.000",
        package_count=3,
    )
    first = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "reuse-single-1", "200.000"),
        headers=admin_headers,
    ).json()
    assert first["actual_weight"] == "329.940"
    returned = client.post(
        f"/api/issues/{first['id']}/return",
        json={"request_id": "reuse-single-1-return"},
        headers=admin_headers,
    ).json()
    returned_package_id = returned["return_order"]["returned_package"]["id"]
    assert returned_package_id == lot["packages"][1]["id"]

    enough = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "50.000"},
        headers=admin_headers,
    ).json()
    assert [item["package_id"] for item in enough["packages"]] == [
        returned_package_id
    ]
    assert enough["actual_weight"] == "129.940"
    assert enough["expected_return_weight"] == "79.940"

    insufficient = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "150.000"},
        headers=admin_headers,
    ).json()
    assert [item["package_id"] for item in insufficient["packages"]] == [
        returned_package_id,
        lot["packages"][2]["id"],
    ]
    assert insufficient["actual_weight"] == "294.940"
    assert insufficient["expected_return_weight"] == "144.940"


def test_historical_issue_uses_return_that_happened_before_its_date(
    client, admin_headers, material_factory
):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from tests.stock_helpers import initial_stock_payload

    tz = ZoneInfo("Asia/Shanghai")

    def ago(**kwargs) -> datetime:
        return datetime.now(tz) - timedelta(**kwargs)

    material = material_factory(code="ISSUE-HIST-REUSE")
    lot = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            material["id"],
            "hist-reuse-in",
            "LOT-HIST-REUSE",
            [
                {"weight": "165.000", "opened": True},
                {"weight": "165.000", "opened": False},
                {"weight": "165.000", "opened": False},
            ],
            package_weight="165.000",
            expiry_days=20,
            received_at=ago(hours=10).isoformat(),
        ),
        headers=admin_headers,
    ).json()
    returned_package_id = lot["packages"][1]["id"]

    first = client.post(
        "/api/issues",
        json={
            "request_id": "hist-reuse-1",
            "material_id": material["id"],
            "requested_weight": "200.000",
            "issued_at": ago(hours=8).isoformat(),
        },
        headers=admin_headers,
    ).json()
    client.post(
        f"/api/issues/{first['id']}/return",
        json={
            "request_id": "hist-reuse-1-return",
            "returned_at": ago(hours=7).isoformat(),
        },
        headers=admin_headers,
    )

    after_return = client.post(
        "/api/issues/preview",
        json={
            "material_id": material["id"],
            "requested_weight": "50.000",
            "issued_at": ago(hours=6).isoformat(),
        },
        headers=admin_headers,
    ).json()
    assert [item["package_id"] for item in after_return["packages"]] == [
        returned_package_id
    ]
    assert after_return["actual_weight"] == "130.000"

    before_return = client.post(
        "/api/issues/preview",
        json={
            "material_id": material["id"],
            "requested_weight": "50.000",
            "issued_at": ago(hours=7, minutes=30).isoformat(),
        },
        headers=admin_headers,
    ).json()
    assert before_return["packages"][0]["package_id"] == lot["packages"][2]["id"]
    assert before_return["packages"][0]["opened"] is False
