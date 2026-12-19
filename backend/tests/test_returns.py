from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app.models import (
    InventoryLot,
    InventoryPackage,
    InventoryTransaction,
    IssueOrder,
    PackageStatus,
    ReturnOrder,
    TransactionType,
)
from tests.issue_helpers import create_sampled_lot, issue_payload


def test_issue_and_return_request_id_idempotency_and_conflicts(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="IDEM-ISSUE", material_type="BULK")
    sampled = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "idem",
        "LOT-IDEM",
        actual_weight="8.000",
    )
    payload = issue_payload(material["id"], "issue-idem", "4.000")
    first = client.post("/api/issues", json=payload, headers=admin_headers)
    retry = client.post("/api/issues", json=payload, headers=admin_headers)
    assert first.status_code == 201
    assert retry.status_code == 201
    assert retry.json()["id"] == first.json()["id"]
    assert db_session.scalar(select(func.count(IssueOrder.id))) == 1
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.transaction_type == TransactionType.ISSUE
        )
    ) == 1

    conflict = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-idem", "3.000"),
        headers=admin_headers,
    )
    assert conflict.status_code == 409
    issue_id = first.json()["id"]
    return_payload = {"request_id": "return-idem", "remark": "退料"}
    returned = client.post(
        f"/api/issues/{issue_id}/return", json=return_payload, headers=admin_headers
    )
    return_retry = client.post(
        f"/api/issues/{issue_id}/return", json=return_payload, headers=admin_headers
    )
    assert returned.status_code == 200
    assert return_retry.status_code == 200
    assert return_retry.json()["return_order"]["id"] == returned.json()["return_order"]["id"]
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 1
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.transaction_type == TransactionType.RETURN
        )
    ) == 1
    returned_package_id = returned.json()["return_order"]["returned_package"]["id"]
    assert returned_package_id == sampled["packages"][0]["id"]
    assert db_session.get(InventoryPackage, returned_package_id).current_weight == Decimal("3.940")

    return_conflict = client.post(
        f"/api/issues/{issue_id}/return",
        json={"request_id": "return-idem", "remark": "不同内容"},
        headers=admin_headers,
    )
    assert return_conflict.status_code == 409
    repeated = client.post(
        f"/api/issues/{issue_id}/return",
        json={"request_id": "return-new-id"},
        headers=admin_headers,
    )
    assert repeated.status_code == 409
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 1
    assert db_session.get(InventoryPackage, returned_package_id).current_weight == Decimal("3.940")
    assert db_session.get(InventoryPackage, sampled["packages"][0]["id"]).status == PackageStatus.AVAILABLE
    assert db_session.scalar(select(func.count(InventoryPackage.id))) == 1


def test_return_allows_next_day_after_issue_and_rejects_beyond(
    client, admin_headers, material_factory
):
    material = material_factory(code="RETURN-NEXT-DAY", material_type="BULK")
    create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "nextday",
        "LOT-NEXTDAY",
        actual_weight="8.000",
    )
    issued_at = datetime.now(timezone.utc) - timedelta(hours=2)
    issue = client.post(
        "/api/issues",
        json=issue_payload(
            material["id"], "issue-nextday", "4.000", issued_at=issued_at.isoformat()
        ),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_id = issue.json()["id"]

    beyond = client.post(
        f"/api/issues/{issue_id}/return",
        json={
            "request_id": "return-beyond-next-day",
            "returned_at": (issued_at + timedelta(days=2)).isoformat(),
        },
        headers=admin_headers,
    )
    assert beyond.status_code == 400, beyond.text

    allowed = client.post(
        f"/api/issues/{issue_id}/return",
        json={
            "request_id": "return-next-day",
            "returned_at": (issued_at + timedelta(days=1)).isoformat(),
        },
        headers=admin_headers,
    )
    assert allowed.status_code == 200, allowed.text
    body = allowed.json()
    assert body["status"] == "CLOSED"
    assert body["return_order"] is not None


def test_return_permissions_and_issue_write_permissions(
    client, admin_headers, role_headers, material_factory, db_session
):
    material = material_factory(code="RETURN-ROLE", material_type="BULK")
    create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "return-role",
        "LOT-RETURN-ROLE",
        actual_weight="8.000",
    )
    preview = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "4.000"},
        headers=role_headers["viewer"],
    )
    assert preview.status_code == 200
    for role in ("sampler", "viewer"):
        denied_issue = client.post(
            "/api/issues",
            json=issue_payload(material["id"], f"issue-denied-{role}", "4.000"),
            headers=role_headers[role],
        )
        assert denied_issue.status_code == 403

    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-return-role", "4.000"),
        headers=role_headers["production"],
    ).json()
    for role in ("production", "sampler", "viewer"):
        denied = client.post(
            f"/api/issues/{issue['id']}/return",
            json={"request_id": f"return-denied-{role}"},
            headers=role_headers[role],
        )
        assert denied.status_code == 403
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 0
    allowed = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "return-role-warehouse"},
        headers=role_headers["warehouse"],
    )
    assert allowed.status_code == 200


def test_expired_return_closes_issue_and_writes_return_and_expired_transactions(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="RETURN-EXPIRED", material_type="BULK")
    sampled = create_sampled_lot(
        client,
        admin_headers,
        material["id"],
        "return-expired",
        "LOT-RETURN-EXPIRED",
        actual_weight="8.000",
        expiry_days=10,
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(material["id"], "issue-return-expired", "4.000"),
        headers=admin_headers,
    ).json()
    lot = db_session.get(InventoryLot, sampled["lot_id"])
    lot.expiry_date = date.today() - timedelta(days=1)
    db_session.commit()

    response = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "return-expired"},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "CLOSED"
    returned_package = body["return_order"]["returned_package"]
    assert returned_package["id"] == sampled["packages"][0]["id"]
    assert returned_package["initial_weight"] == "8.000"
    assert returned_package["status"] == "EXPIRED"
    assert returned_package["current_weight"] == "3.940"
    assert body["return_order"]["expiry_date"] == str(date.today() - timedelta(days=1))

    transactions = db_session.scalars(
        select(InventoryTransaction).where(
            InventoryTransaction.return_order_id == body["return_order"]["id"]
        )
    ).all()
    assert {transaction.transaction_type for transaction in transactions} == {
        TransactionType.RETURN,
        TransactionType.EXPIRED,
    }
    expired = next(
        transaction
        for transaction in transactions
        if transaction.transaction_type == TransactionType.EXPIRED
    )
    assert expired.request_id.startswith("EXPIRED-")
    assert len(expired.request_id) <= 100
    assert expired.operator_id == body["return_order"]["operator_id"]
    assert expired.operator_name == body["return_order"]["operator_name"]
    assert expired.package_details[0].package_id == returned_package["id"]
    preview = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "1.000"},
        headers=admin_headers,
    ).json()
    assert preview["can_issue"] is False
    assert preview["total_available_weight"] == "0.000"
