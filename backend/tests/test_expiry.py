from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.models import (
    InventoryLot,
    InventoryPackage,
    InventoryTransaction,
    PackageStatus,
    TransactionType,
)
from tests.issue_helpers import create_sampled_lot, issue_payload


def test_manual_expire_idempotency_and_issued_packages_are_untouched(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="MANUAL-EXPIRE")
    sampled = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "manual-expire",
        "LOT-MANUAL-EXPIRE",
        package_count=2,
        expiry_days=10,
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "manual-expire-issue", "30.000"),
        headers=admin_headers,
    ).json()
    issued_package = sampled["packages"][0]
    remaining_package = sampled["packages"][1]
    lot = db_session.get(InventoryLot, sampled["lot_id"])
    lot.expiry_date = date.today() - timedelta(days=1)
    db_session.commit()

    payload = {"request_id": "manual-expire-request", "remark": "人工过期"}
    first = client.post(
        f"/api/lots/{lot.id}/expire", json=payload, headers=admin_headers
    )
    assert first.status_code == 200, first.text
    body = first.json()
    packages = {package["id"]: package for package in body["packages"]}
    assert packages[remaining_package["id"]]["status"] == "EXPIRED"
    assert packages[remaining_package["id"]]["current_weight"] == "165.000"
    assert packages[issued_package["id"]]["status"] == "ISSUED"
    assert packages[issued_package["id"]]["current_weight"] == "0.000"
    assert body["status"] == "CLOSED"

    transaction = db_session.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.request_id == "manual-expire-request"
        )
    )
    assert transaction.transaction_type == TransactionType.EXPIRED
    assert transaction.material_id == material["id"]
    assert transaction.quantity == Decimal("165.000")
    assert len(transaction.package_details) == 1
    assert transaction.package_details[0].package_id == remaining_package["id"]
    assert transaction.operator_name == "测试管理员"

    retry = client.post(
        f"/api/lots/{lot.id}/expire", json=payload, headers=admin_headers
    )
    assert retry.status_code == 200
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.transaction_type == TransactionType.EXPIRED
        )
    ) == 1
    conflict = client.post(
        f"/api/lots/{lot.id}/expire",
        json={"request_id": "manual-expire-request", "remark": "不同备注"},
        headers=admin_headers,
    )
    assert conflict.status_code == 409
    repeated = client.post(
        f"/api/lots/{lot.id}/expire",
        json={"request_id": "manual-expire-new-request"},
        headers=admin_headers,
    )
    assert repeated.status_code == 409
    assert db_session.get(InventoryPackage, issued_package["id"]).status == PackageStatus.ISSUED
    assert issue["status"] == "ISSUED"


def test_expiry_warning_due_day_and_unprocessed_expired_lot(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="EXPIRY-LIST")
    far = create_sampled_lot(
        client, admin_headers, material["id"], "expiry-far", "LOT-EXPIRY-FAR", expiry_days=40
    )
    today = create_sampled_lot(
        client, admin_headers, material["id"], "expiry-today", "LOT-EXPIRY-TODAY", expiry_days=0
    )
    soon = create_sampled_lot(
        client, admin_headers, material["id"], "expiry-soon", "LOT-EXPIRY-SOON", expiry_days=10
    )
    old = create_sampled_lot(
        client, admin_headers, material["id"], "expiry-old", "LOT-EXPIRY-OLD", expiry_days=5
    )
    old_lot = db_session.get(InventoryLot, old["lot_id"])
    old_lot.expiry_date = date.today() - timedelta(days=1)
    db_session.commit()

    response = client.get("/api/expiry", headers=admin_headers)
    assert response.status_code == 200, response.text
    items = {item["lot"]["id"]: item for item in response.json()}
    assert far["lot_id"] not in items
    assert items[today["lot_id"]]["days_to_expiry"] == 0
    assert items[today["lot_id"]]["expiry_status"] == "EXPIRING"
    assert items[today["lot_id"]]["pending_processing"] is False
    assert items[soon["lot_id"]]["days_to_expiry"] == 10
    assert items[old["lot_id"]]["expiry_status"] == "EXPIRED_PENDING"
    assert items[old["lot_id"]]["pending_processing"] is True

    denied = client.post(
        f"/api/lots/{today['lot_id']}/expire",
        json={"request_id": "expire-not-due"},
        headers=admin_headers,
    )
    assert denied.status_code == 409
    unchanged = client.get(f"/api/lots/{today['lot_id']}", headers=admin_headers).json()
    assert unchanged["packages"][0]["status"] == "AVAILABLE"
