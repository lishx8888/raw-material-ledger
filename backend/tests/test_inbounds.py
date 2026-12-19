from datetime import date, timedelta

from sqlalchemy import func, select

from app.models import (
    InboundOrder,
    InventoryLot,
    InventoryPackage,
    InventoryTransaction,
    InventoryTransactionPackage,
)


def make_inbound_payload(
    material_id: int,
    request_id: str,
    lot_number: str,
    **overrides,
):
    payload = {
        "request_id": request_id,
        "material_id": material_id,
        "lot_number": lot_number,
        "supplier": "批次供应商",
        "supplier_batch_number": f"SUP-{lot_number}",
        "production_date": str(date.today() - timedelta(days=1)),
        "expiry_date": str(date.today() + timedelta(days=30)),
        "received_at": "2026-12-18T09:30:00+08:00",
        "remark": "API测试入库",
        "package_weight": "165.000",
        "package_count": 2,
    }
    payload.update(overrides)
    return payload


def test_full_package_batches_and_query_responses(
    client, admin_headers, material_factory
):
    material = material_factory()
    payload_165 = make_inbound_payload(material["id"], "in-165", "LOT-165")
    payload_120 = make_inbound_payload(
        material["id"],
        "in-120",
        "LOT-120",
        package_weight="120.000",
        package_count=1,
        supplier="另一家供应商",
    )
    first = client.post("/api/inbounds", json=payload_165, headers=admin_headers)
    second = client.post("/api/inbounds", json=payload_120, headers=admin_headers)
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    body_165 = first.json()
    body_120 = second.json()
    assert body_165["package_weight"] == "165.000"
    assert body_165["total_weight"] == "330.000"
    assert body_165["package_count"] == 2
    assert body_120["package_weight"] == "120.000"
    assert body_120["total_weight"] == "120.000"
    assert body_120["supplier"] == "另一家供应商"
    assert body_165["lot_status"] == "PENDING_SAMPLE"
    assert all(p["status"] == "PENDING_SAMPLE" for p in body_165["packages"])

    inbound_list = client.get(
        "/api/inbounds",
        params={"material_id": material["id"], "status": "PENDING_SAMPLE"},
        headers=admin_headers,
    )
    assert inbound_list.status_code == 200
    assert len(inbound_list.json()) == 2
    assert "packages" not in inbound_list.json()[0]

    detail = client.get(
        f"/api/inbounds/{body_165['id']}", headers=admin_headers
    )
    assert detail.status_code == 200
    assert len(detail.json()["packages"]) == 2

    lots = client.get(
        "/api/lots",
        params={
            "status": "PENDING_SAMPLE",
            "material_id": material["id"],
            "lot_number": "120",
        },
        headers=admin_headers,
    )
    assert lots.status_code == 200
    assert len(lots.json()) == 1
    lot_id = lots.json()[0]["id"]
    lot_detail = client.get(f"/api/lots/{lot_id}", headers=admin_headers)
    assert lot_detail.status_code == 200
    assert lot_detail.json()["material"]["id"] == material["id"]
    assert len(lot_detail.json()["packages"]) == 1


def test_inbound_request_id_retry_conflict_and_rollback(
    client, admin_headers, material_factory, db_session
):
    material = material_factory()
    payload = make_inbound_payload(material["id"], "in-idempotent", "LOT-IDEMPOTENT")
    first = client.post("/api/inbounds", json=payload, headers=admin_headers)
    retry = client.post("/api/inbounds", json=payload, headers=admin_headers)
    assert first.status_code == 201
    assert retry.status_code == 201
    assert retry.json()["id"] == first.json()["id"]
    assert retry.json()["order_no"] == first.json()["order_no"]

    conflicting = dict(payload, lot_number="LOT-CHANGED")
    conflict = client.post("/api/inbounds", json=conflicting, headers=admin_headers)
    assert conflict.status_code == 409
    assert "request_id" in conflict.json()["detail"]

    duplicate_lot = dict(payload, request_id="in-other-request")
    duplicate = client.post("/api/inbounds", json=duplicate_lot, headers=admin_headers)
    assert duplicate.status_code == 409
    assert "批号" in duplicate.json()["detail"]

    assert db_session.scalar(select(func.count(InboundOrder.id))) == 1
    assert db_session.scalar(select(func.count(InventoryLot.id))) == 1
    assert db_session.scalar(select(func.count(InventoryPackage.id))) == 2
    assert db_session.scalar(select(func.count(InventoryTransaction.id))) == 1
    assert db_session.scalar(select(func.count(InventoryTransactionPackage.id))) == 2


def test_inbound_and_sampling_role_permissions(
    client, role_headers, material_factory
):
    material = material_factory()
    payload = make_inbound_payload(material["id"], "in-role", "LOT-ROLE")
    warehouse = client.post(
        "/api/inbounds", json=payload, headers=role_headers["warehouse"]
    )
    assert warehouse.status_code == 201, warehouse.text

    for role in ("production", "viewer", "sampler"):
        denied = client.post(
            "/api/inbounds",
            json=make_inbound_payload(
                material["id"], f"in-denied-{role}", f"LOT-DENIED-{role}"
            ),
            headers=role_headers[role],
        )
        assert denied.status_code == 403

    package_id = warehouse.json()["packages"][0]["id"]
    for role in ("warehouse", "production", "viewer"):
        denied_sample = client.post(
            f"/api/inbounds/{warehouse.json()['id']}/sample",
            json={"request_id": f"sample-denied-{role}", "package_id": package_id},
            headers=role_headers[role],
        )
        assert denied_sample.status_code == 403

    sampled = client.post(
        f"/api/inbounds/{warehouse.json()['id']}/sample",
        json={"request_id": "sample-by-sampler", "package_id": package_id},
        headers=role_headers["sampler"],
    )
    assert sampled.status_code == 200, sampled.text
    assert sampled.json()["sample"]["operator_name"] == "sampler测试员"
