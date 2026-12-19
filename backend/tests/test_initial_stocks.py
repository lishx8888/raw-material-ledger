from sqlalchemy import func, select

from app.models import (
    InboundOrder,
    InventoryTransaction,
    SampleRecord,
    TransactionType,
)
from tests.stock_helpers import initial_stock_payload


def test_initial_stock_full_and_bulk_without_sampling_and_idempotency(
    client, admin_headers, role_headers, material_factory, db_session
):
    full_material = material_factory(code="INITIAL-FULL")
    payload = initial_stock_payload(
        full_material["id"],
        "initial-full-request",
        "LOT-INITIAL-FULL",
        [
            {"weight": "10.500", "opened": True},
            {"weight": "20.000", "opened": False},
        ],
    )
    first = client.post("/api/initial-stocks", json=payload, headers=admin_headers)
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["status"] == "COMPLETED"
    assert body["lot_status"] == "ACTIVE"
    assert body["total_weight"] == "30.500"
    assert body["sample"] is None
    assert "期初初始化" in body["remark"]
    assert [package["current_weight"] for package in body["packages"]] == [
        "10.500",
        "20.000",
    ]
    assert [package["initial_weight"] for package in body["packages"]] == [
        "10.500",
        "20.000",
    ]

    retry = client.post("/api/initial-stocks", json=payload, headers=admin_headers)
    assert retry.status_code == 201
    assert retry.json()["id"] == body["id"]
    conflict_payload = initial_stock_payload(
        full_material["id"],
        "initial-full-request",
        "LOT-INITIAL-FULL",
        [{"weight": "9.000", "opened": True}],
    )
    conflict = client.post(
        "/api/initial-stocks", json=conflict_payload, headers=admin_headers
    )
    assert conflict.status_code == 409

    bulk_material = material_factory(code="INITIAL-BULK", material_type="BULK")
    bulk = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            bulk_material["id"],
            "initial-bulk-request",
            "LOT-INITIAL-BULK",
            [{"weight": "8.000", "opened": True}],
            package_weight="8.000",
        ),
        headers=admin_headers,
    )
    assert bulk.status_code == 201
    assert bulk.json()["packages"][0]["status"] == "AVAILABLE"
    denied = client.post(
        "/api/initial-stocks",
        json=initial_stock_payload(
            bulk_material["id"],
            "initial-denied",
            "LOT-INITIAL-DENIED",
            [{"weight": "1.000", "opened": False}],
        ),
        headers=role_headers["viewer"],
    )
    assert denied.status_code == 403
    empty = dict(payload, request_id="initial-empty", lot_number="LOT-EMPTY", packages=[])
    assert client.post(
        "/api/initial-stocks", json=empty, headers=admin_headers
    ).status_code == 422
    negative = dict(
        payload,
        request_id="initial-negative",
        lot_number="LOT-NEGATIVE",
        packages=[{"weight": "-1.000", "opened": False}],
    )
    assert client.post(
        "/api/initial-stocks", json=negative, headers=admin_headers
    ).status_code == 422

    assert db_session.scalar(select(func.count(InboundOrder.id))) == 2
    assert db_session.scalar(select(func.count(SampleRecord.id))) == 0
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.transaction_type == TransactionType.SAMPLE
        )
    ) == 0
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.transaction_type == TransactionType.INBOUND
        )
    ) == 2
