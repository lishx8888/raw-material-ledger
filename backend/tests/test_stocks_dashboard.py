from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.models import InventoryPackage, PackageStatus, TransactionType, InventoryTransaction
from tests.issue_helpers import create_sampled_lot, issue_payload
from tests.stock_helpers import initial_stock_payload
from tests.test_inbounds import make_inbound_payload


def test_issuable_packages_follow_issue_fifo_order(
    client, admin_headers, material_factory
):
    from tests.issue_helpers import create_sampled_lot, issue_payload

    material = material_factory(code="QUEUE-1", name="队列原料")
    create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "queue-a",
        "LOT-QUEUE-A",
        package_weight="165.000",
        package_count=2,
        expiry_days=30,
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "queue-issue", "200.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()
    returned = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={"request_id": "queue-return"},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    returned_package_id = returned.json()["return_order"]["returned_package"]["id"]
    assert returned.json()["return_order"]["return_weight"] == "129.940"

    same_name = material_factory(code="QUEUE-2", name="队列原料")
    create_sampled_lot(
        client,
        admin_headers,
        same_name["id"],
        "queue-b",
        "LOT-QUEUE-B",
        package_weight="50.000",
        package_count=1,
        expiry_days=30,
    )
    other = material_factory(code="QUEUE-OTHER", name="其他队列原料")
    from tests.test_inbounds import make_inbound_payload

    pending = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            other["id"],
            "queue-other-in",
            "LOT-QUEUE-OTHER",
            package_weight="100.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert pending.status_code == 201, pending.text

    response = client.get("/api/stocks/issuable-packages", headers=admin_headers)
    assert response.status_code == 200, response.text
    rows = response.json()
    queue_rows = [row for row in rows if row["material_name"] == "队列原料"]
    assert [row["lot_number"] for row in queue_rows] == [
        "LOT-QUEUE-A",
        "LOT-QUEUE-B",
    ]
    first = queue_rows[0]
    assert first["package_id"] == returned_package_id
    assert first["is_last_returned"] is True
    assert first["current_weight"] == "129.940"
    assert first["last_return_weight"] == "129.940"
    assert first["last_return_lot_number"] == "LOT-QUEUE-A"
    assert first["last_return_expiry_date"] is not None
    assert first["package_weight"] == "165.000"
    assert first["material_code"] == "QUEUE-1"
    assert first["unit"] == "kg"
    assert first["lot_status"] == "ACTIVE"
    assert first["supplier"] is not None
    assert first["received_at"] is not None
    assert first["expiry_date"] is not None
    second = queue_rows[1]
    assert second["lot_number"] == "LOT-QUEUE-B"
    assert second["material_code"] == "QUEUE-2"
    assert second["current_weight"] == "49.940"
    assert second["is_last_returned"] is False
    assert second["last_return_weight"] == "129.940"
    assert second["last_return_lot_number"] == "LOT-QUEUE-A"
    assert all(row["material_name"] != "其他队列原料" for row in rows)



def test_stock_categories_lot_package_views_and_dashboard(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="STOCK-CATEGORIES")
    pending_response = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "stock-pending-inbound",
            "LOT-STOCK-PENDING",
            package_weight="120.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=60)),
        ),
        headers=admin_headers,
    )
    assert pending_response.status_code == 201
    pending = pending_response.json()
    issued = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "stock-issued",
        "LOT-STOCK-ISSUED",
        package_weight="8.000",
        expiry_days=10,
    )
    available = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "stock-available",
        "LOT-STOCK-AVAILABLE",
        expiry_days=30,
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "stock-open-issue", "4.000"),
        headers=admin_headers,
    ).json()
    expired = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            material["id"],
            "stock-expired-initial",
            "LOT-STOCK-EXPIRED",
            [{"weight": "10.000", "opened": True}],
            package_weight="10.000",
            expiry_days=-1,
        ),
        headers=admin_headers,
    )
    assert expired.status_code == 201, expired.text
    assert expired.json()["lot_status"] == "CLOSED"
    assert expired.json()["packages"][0]["status"] == "EXPIRED"

    summary_response = client.get(
        "/api/stocks/summary",
        params={"material_id": material["id"]},
        headers=admin_headers,
    )
    assert summary_response.status_code == 200, summary_response.text
    summary = summary_response.json()[0]
    assert summary["available_weight"] == "164.940"
    assert summary["pending_sample_weight"] == "120.000"
    assert summary["issued_unreturned_weight"] == "7.940"
    assert summary["expired_weight"] == "10.000"
    assert summary["total_weight"] == "302.880"

    lots = client.get(
        "/api/stocks/lots",
        params={"material_id": material["id"], "status": "CLOSED"},
        headers=admin_headers,
    ).json()
    assert len(lots) == 1
    assert lots[0]["expired_weight"] == "10.000"
    assert lots[0]["packaging_mode"] == "BULK"
    assert lots[0]["received_at"] is not None
    packages = client.get(
        "/api/stocks/packages",
        params={"material_id": material["id"], "status": "PENDING_SAMPLE"},
        headers=admin_headers,
    ).json()
    assert len(packages) == 1
    assert packages[0]["lot_number"] == "LOT-STOCK-PENDING"
    assert packages[0]["current_weight"] == "120.000"

    dashboard = client.get("/api/dashboard", headers=admin_headers).json()
    assert dashboard["pending_inbound_count"] == 1
    assert dashboard["pending_return_count"] == 1
    assert dashboard["expiring_lot_count"] == 1
    assert dashboard["expired_weight"] == "10.000"
    assert dashboard["available_weight"] == "164.940"

    returned = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "stock-open-return"},
        headers=admin_headers,
    )
    assert returned.status_code == 200
    after = client.get(
        "/api/stocks/summary",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()[0]
    assert after["available_weight"] == "168.880"
    assert after["issued_unreturned_weight"] == "0.000"
    assert after["pending_sample_weight"] == "120.000"
    assert after["expired_weight"] == "10.000"
    assert after["total_weight"] == "298.880"
    dashboard_after = client.get("/api/dashboard", headers=admin_headers).json()
    assert dashboard_after["pending_return_count"] == 0

    transaction_materials = db_session.scalars(
        select(InventoryTransaction.material_id).where(
            InventoryTransaction.transaction_type == TransactionType.ISSUE
        )
    ).all()
    assert transaction_materials == [material["id"]]
    original = db_session.get(InventoryPackage, issued["packages"][0]["id"])
    assert original.status == PackageStatus.AVAILABLE
    assert original.current_weight == Decimal("3.940")
