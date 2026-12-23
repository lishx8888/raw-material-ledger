from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.models import (
    InboundOrder,
    InventoryLot,
    InventoryPackage,
    InventoryTransaction,
    IssueOrder,
    ReturnOrder,
    SampleRecord,
)
from tests.test_inbounds import make_inbound_payload


TZ = ZoneInfo("Asia/Shanghai")


def ago(**kwargs) -> datetime:
    return datetime.now(TZ) - timedelta(**kwargs)


def create_chain(client, headers, material_id: int, prefix: str):
    inbound_payload = make_inbound_payload(
        material_id,
        f"{prefix}-in",
        f"LOT-{prefix}",
        received_at=ago(hours=5).isoformat(),
        package_count=2,
    )
    inbound_response = client.post("/api/inbounds", json=inbound_payload, headers=headers)
    assert inbound_response.status_code == 201, inbound_response.text
    inbound = inbound_response.json()
    sample_response = client.post(
        f"/api/inbounds/{inbound['id']}/sample",
        json={
            "request_id": f"{prefix}-sample",
            "package_id": inbound["packages"][0]["id"],
            "sampled_at": ago(hours=4).isoformat(),
        },
        headers=headers,
    )
    assert sample_response.status_code == 200, sample_response.text
    sampled = sample_response.json()
    issue_response = client.post(
        "/api/issues",
        json={
            "request_id": f"{prefix}-issue",
            "material_id": material_id,
            "requested_weight": "30.000",
            "issued_at": ago(hours=3).isoformat(),
        },
        headers=headers,
    )
    assert issue_response.status_code == 201, issue_response.text
    issue = issue_response.json()
    return_response = client.post(
        f"/api/issues/{issue['id']}/return",
        json={
            "request_id": f"{prefix}-return",
            "returned_at": ago(hours=2).isoformat(),
        },
        headers=headers,
    )
    assert return_response.status_code == 200, return_response.text
    return inbound_payload, sampled, issue, return_response.json()


def test_inbound_deletion_preserves_and_restores_downstream_records(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="DELETE-INBOUND")
    original, sampled, issue, returned = create_chain(
        client, admin_headers, material["id"], "din"
    )
    sample = sampled["sample"]
    returned_order = returned["return_order"]

    deleted = client.delete(f"/api/inbounds/{sampled['id']}", headers=admin_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["pending_inbound_count"] == 1
    assert deleted.json()["pending_sample_count"] == 1
    assert deleted.json()["pending_issue_count"] == 1
    assert deleted.json()["pending_return_count"] == 1
    assert client.get(f"/api/inbounds/{sampled['id']}", headers=admin_headers).status_code == 404
    assert db_session.get(InboundOrder, sampled["id"]) is None
    assert db_session.get(SampleRecord, sample["id"]) is not None
    assert db_session.get(IssueOrder, issue["id"]) is not None
    assert db_session.get(ReturnOrder, returned_order["id"]) is not None
    lot = db_session.get(InventoryLot, sampled["lot_id"])
    assert lot.inbound_order_id is None
    assert lot.pending_order_no == sampled["order_no"]
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.request_id == original["request_id"]
        )
    ) == 0

    suspended = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert suspended["pending_reentry"] is True
    assert suspended["actual_weight"] == "0.000"
    assert suspended["packages"] == []
    assert suspended["return_order"]["pending_reentry"] is True
    current_downstream = db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.request_id.in_(
                [sample["request_id"], issue["request_id"], returned_order["request_id"]]
            ),
            InventoryTransaction.is_current.is_(True),
        )
    )
    assert current_downstream == 0
    summary = client.get(
        "/api/stocks/summary", params={"material_id": material["id"]}, headers=admin_headers
    ).json()[0]
    assert summary["total_weight"] == "0.000"

    corrected = make_inbound_payload(
        material["id"],
        "din-corrected-in",
        original["lot_number"],
        received_at=original["received_at"],
        package_count=1,
    )
    restored = client.post("/api/inbounds", json=corrected, headers=admin_headers)
    assert restored.status_code == 201, restored.text
    body = restored.json()
    assert body["order_no"] == sampled["order_no"]
    assert body["lot_id"] == sampled["lot_id"]
    assert body["package_count"] == 1
    assert body["packages"][0]["id"] == sampled["packages"][0]["id"]
    assert body["sample"]["pending_reentry"] is False
    assert db_session.scalar(
        select(func.count(InventoryLot.id)).where(InventoryLot.material_id == material["id"])
    ) == 1
    assert db_session.get(InventoryPackage, sampled["packages"][1]["id"]).is_retired is True
    recovered = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert recovered["pending_reentry"] is False
    assert recovered["actual_weight"] == "164.940"
    assert recovered["returned_weight"] == "134.940"
    assert recovered["return_order"]["id"] == returned_order["id"]
    assert recovered["return_order"]["pending_reentry"] is False


def test_sample_deletion_suspends_issue_and_resampling_restores_it(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="DELETE-SAMPLE")
    _, sampled, issue, _ = create_chain(client, admin_headers, material["id"], "dsa")
    sample = sampled["sample"]

    deleted = client.delete(f"/api/inbounds/samples/{sample['id']}", headers=admin_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["pending_issue_count"] == 1
    assert deleted.json()["pending_return_count"] == 1
    assert db_session.get(SampleRecord, sample["id"]) is None
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.request_id == sample["request_id"]
        )
    ) == 0
    suspended = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert suspended["pending_reentry"] is True

    resampled = client.post(
        f"/api/inbounds/{sampled['id']}/sample",
        json={
            "request_id": "dsa-corrected-sample",
            "package_id": sampled["packages"][0]["id"],
            "sampled_at": ago(hours=4).isoformat(),
        },
        headers=admin_headers,
    )
    assert resampled.status_code == 200, resampled.text
    recovered = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert recovered["pending_reentry"] is False
    assert recovered["actual_weight"] == "164.940"
    assert recovered["returned_weight"] == "134.940"


def test_issue_deletion_retains_orphan_return_and_restore_return_id_relinks(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="DELETE-ISSUE")
    _, sampled, issue, returned = create_chain(
        client, admin_headers, material["id"], "dis"
    )
    returned_order = returned["return_order"]

    deleted = client.delete(f"/api/issues/{issue['id']}", headers=admin_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["pending_return_count"] == 1
    assert db_session.get(IssueOrder, issue["id"]) is None
    orphan = db_session.get(ReturnOrder, returned_order["id"])
    assert orphan.issue_order_id is None
    assert orphan.pending_reentry is True
    assert client.get(f"/api/issues/{issue['id']}", headers=admin_headers).status_code == 404

    pending = client.get(
        "/api/returns", params={"pending_reentry": True}, headers=admin_headers
    )
    assert pending.status_code == 200, pending.text
    pending_order = pending.json()[0]
    assert pending_order["issue_order_id"] is None
    assert pending_order["issue_order_no"] == issue["order_no"]
    assert pending_order["issue_requested_weight"] == "30.000"
    assert pending_order["material"]["id"] == material["id"]
    package = db_session.get(InventoryPackage, sampled["packages"][0]["id"])
    assert str(package.current_weight) == "164.940"

    restored = client.post(
        "/api/issues",
        json={
            "request_id": "dis-corrected-issue",
            "material_id": material["id"],
            "requested_weight": "30.000",
            "issued_at": issue["issued_at"],
            "restore_return_id": returned_order["id"],
        },
        headers=admin_headers,
    )
    assert restored.status_code == 201, restored.text
    assert restored.json()["order_no"] == issue["order_no"]
    assert restored.json()["return_order"]["id"] == returned_order["id"]
    assert restored.json()["return_order"]["pending_reentry"] is False
    db_session.refresh(orphan)
    assert orphan.issue_order_id == restored.json()["id"]


def test_return_deletion_reopens_issue_and_allows_corrected_return(
    client, admin_headers, role_headers, material_factory, db_session
):
    material = material_factory(code="DELETE-RETURN")
    _, _, issue, returned = create_chain(client, admin_headers, material["id"], "dre")
    returned_order = returned["return_order"]

    denied = client.delete(
        f"/api/returns/{returned_order['id']}", headers=role_headers["warehouse"]
    )
    assert denied.status_code == 403
    deleted = client.delete(f"/api/returns/{returned_order['id']}", headers=admin_headers)
    assert deleted.status_code == 200, deleted.text
    assert db_session.get(ReturnOrder, returned_order["id"]) is None
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.return_order_id == returned_order["id"]
        )
    ) == 0
    reopened = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert reopened["status"] == "ISSUED"
    assert reopened["returned_weight"] == "0.000"
    assert reopened["return_order"] is None

    corrected = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "dre-corrected-return", "returned_at": ago(hours=1).isoformat()},
        headers=admin_headers,
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["returned_weight"] == "134.940"
    assert corrected.json()["return_order"]["request_id"] == "dre-corrected-return"


def test_inbound_deletion_lists_pending_sample_and_allows_admin_delete(
    client, admin_headers, role_headers, material_factory, db_session
):
    material = material_factory(code="DELETE-PENDING-SAMPLE")
    _, sampled, issue, returned = create_chain(
        client, admin_headers, material["id"], "dpend"
    )
    sample = sampled["sample"]

    deleted = client.delete(f"/api/inbounds/{sampled['id']}", headers=admin_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["pending_sample_count"] == 1

    pending = client.get(
        "/api/inbounds/samples/pending-reentry", headers=admin_headers
    )
    assert pending.status_code == 200, pending.text
    rows = pending.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == sampled["lot_id"]
    assert row["pending_reentry"] is True
    assert row["inbound_order_id"] is None
    assert row["inbound_order_no"] is None
    assert row["material"]["id"] == material["id"]
    assert row["lot_number"] == sampled["lot_number"]
    assert row["sample"]["id"] == sample["id"]
    assert row["sample"]["pending_reentry"] is True
    assert row["sample"]["request_id"] == sample["request_id"]

    viewer = client.get(
        "/api/inbounds/samples/pending-reentry", headers=role_headers["viewer"]
    )
    assert viewer.status_code == 200, viewer.text
    assert len(viewer.json()) == 1

    denied = client.delete(
        f"/api/inbounds/samples/{sample['id']}", headers=role_headers["warehouse"]
    )
    assert denied.status_code == 403

    removed = client.delete(
        f"/api/inbounds/samples/{sample['id']}", headers=admin_headers
    )
    assert removed.status_code == 200, removed.text
    assert db_session.get(SampleRecord, sample["id"]) is None
    after = client.get(
        "/api/inbounds/samples/pending-reentry", headers=admin_headers
    )
    assert after.status_code == 200
    assert after.json() == []

    suspended_issue = client.get(
        f"/api/issues/{issue['id']}", headers=admin_headers
    ).json()
    assert suspended_issue["pending_reentry"] is True
    suspended_returns = client.get(
        "/api/returns", params={"pending_reentry": True}, headers=admin_headers
    ).json()
    assert [item["id"] for item in suspended_returns] == [
        returned["return_order"]["id"]
    ]


def test_orphan_lot_listing_and_admin_delete_after_inbound_removal(
    client, admin_headers, role_headers, material_factory, db_session
):
    from tests.test_inbounds import make_inbound_payload

    material = material_factory(code="DELETE-ORPHAN-LOT")
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "del-orphan-lot",
            "LOT-ORPHAN-624",
            package_weight="50.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    lot_id = inbound_body["lot_id"]
    package_id = inbound_body["packages"][0]["id"]
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "del-orphan-lot-sample",
            "package_id": package_id,
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    sample_id = sampled.json()["sample"]["id"]

    active_blocked = client.delete(f"/api/lots/{lot_id}", headers=admin_headers)
    assert active_blocked.status_code == 409
    assert "入库管理" in active_blocked.json()["detail"]

    removed_inbound = client.delete(
        f"/api/inbounds/{inbound_body['id']}", headers=admin_headers
    )
    assert removed_inbound.status_code == 200, removed_inbound.text
    lots = client.get(
        "/api/stocks/lots",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()
    assert len(lots) == 1
    assert lots[0]["id"] == lot_id
    assert lots[0]["pending_reentry"] is True
    assert lots[0]["pending_order_no"] == inbound_body["order_no"]

    blocked_by_sample = client.delete(f"/api/lots/{lot_id}", headers=admin_headers)
    assert blocked_by_sample.status_code == 409
    assert "取样" in blocked_by_sample.json()["detail"]

    denied = client.delete(f"/api/lots/{lot_id}", headers=role_headers["warehouse"])
    assert denied.status_code == 403

    removed_sample = client.delete(
        f"/api/inbounds/samples/{sample_id}", headers=admin_headers
    )
    assert removed_sample.status_code == 200, removed_sample.text
    db_session.expire_all()
    assert db_session.get(InventoryLot, lot_id) is None
    assert db_session.get(InventoryPackage, package_id) is None
    assert client.get(
        "/api/stocks/lots",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json() == []



def test_all_deletion_endpoints_require_admin(
    client, admin_headers, role_headers, material_factory
):
    material = material_factory(code="DELETE-ROLES")
    _, sampled, issue, returned = create_chain(
        client, admin_headers, material["id"], "drole"
    )
    endpoints = [
        f"/api/inbounds/{sampled['id']}",
        f"/api/inbounds/samples/{sampled['sample']['id']}",
        f"/api/issues/{issue['id']}",
        f"/api/returns/{returned['return_order']['id']}",
    ]
    for endpoint in endpoints:
        for headers in role_headers.values():
            response = client.delete(endpoint, headers=headers)
            assert response.status_code == 403, (endpoint, response.text)


def test_deleting_unsampled_inbound_removes_unused_orphan_lot(
    client, admin_headers, material_factory, db_session
):
    from tests.test_inbounds import make_inbound_payload

    material = material_factory(code="DELETE-UNSAMPLED")
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "del-unsampled-in",
            "LOT-UNSAMPLED",
            package_weight="50.000",
            package_count=3,
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    body = inbound.json()
    lot_id = body["lot_id"]
    package_ids = [item["id"] for item in body["packages"]]
    assert len(package_ids) == 3

    deleted = client.delete(f"/api/inbounds/{body['id']}", headers=admin_headers)
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["pending_inbound_count"] == 0
    assert deleted.json()["pending_sample_count"] == 0
    db_session.expire_all()
    assert db_session.get(InventoryLot, lot_id) is None
    for package_id in package_ids:
        assert db_session.get(InventoryPackage, package_id) is None
    assert client.get(
        "/api/stocks/lots",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json() == []
    assert client.get(
        "/api/stocks/packages",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json() == []
