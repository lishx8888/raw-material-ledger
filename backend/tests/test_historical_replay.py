from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.models import (
    InventoryPackage,
    InventoryTransaction,
    IssueOrder,
    PackageStatus,
    ReplayRun,
    ReturnOrder,
    SampleRecord,
    TransactionType,
)
from tests.stock_helpers import initial_stock_payload
from tests.test_inbounds import make_inbound_payload


TZ = ZoneInfo("Asia/Shanghai")


def ago(**kwargs) -> datetime:
    return datetime.now(TZ) - timedelta(**kwargs)


def create_initial(
    client,
    headers,
    material_id: int,
    request_id: str,
    lot_number: str,
    weights: list[str],
    received_at: datetime,
    expiry_date: date | None = None,
):
    payload = initial_stock_payload(
        material_id,
        request_id,
        lot_number,
        [
            {"weight": weight, "opened": index == 0}
            for index, weight in enumerate(weights)
        ],
        package_weight=weights[0],
        expiry_days=365,
        received_at=received_at.isoformat(),
    )
    if expiry_date is not None:
        payload["expiry_date"] = str(expiry_date)
    response = client.post("/api/initial-stocks", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def create_issue(client, headers, material_id, request_id, weight, issued_at):
    response = client.post(
        "/api/issues",
        json={
            "request_id": request_id,
            "material_id": material_id,
            "requested_weight": weight,
            "issued_at": issued_at.isoformat(),
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def versions(client, headers, request_id):
    response = client.get(
        f"/api/ledger/transactions/{request_id}/versions", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_historical_issue_replays_fefo_and_relinks_return_with_new_weight(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="HISTORY-REPLAY")
    first = create_initial(
        client, admin_headers, material["id"], "replay-in-a", "REPLAY-A", ["10.000"], ago(hours=10),
        date.today() + timedelta(days=10),
    )
    second = create_initial(
        client, admin_headers, material["id"], "replay-in-b", "REPLAY-B", ["12.000"], ago(hours=9),
        date.today() + timedelta(days=20),
    )
    issue = create_issue(
        client, admin_headers, material["id"], "replay-issue-old", "8.000", ago(hours=8)
    )
    assert issue["actual_weight"] == "10.000"
    returned = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "replay-return-old", "returned_at": ago(hours=7).isoformat()},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["returned_weight"] == "2.000"

    late = create_issue(
        client, admin_headers, material["id"], "replay-issue-late", "1.000", ago(hours=8, minutes=30)
    )
    assert late["packages"][0]["lot_id"] == first["lot_id"]
    replayed = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert replayed["order_no"] == issue["order_no"]
    assert replayed["request_id"] == "replay-issue-old"
    assert replayed["actual_weight"] == "12.000"
    assert replayed["expected_return_weight"] == "4.000"
    assert replayed["returned_weight"] == "4.000"
    assert replayed["return_order"]["id"] == returned.json()["return_order"]["id"]
    assert replayed["return_order"]["lot_id"] == second["lot_id"]
    assert replayed["return_order"]["returned_package"]["id"] == second["packages"][0]["id"]
    assert db_session.scalar(select(func.count(InventoryPackage.id))) == 2

    issue_versions = versions(client, admin_headers, "replay-issue-old")
    assert [item["version_no"] for item in issue_versions] == [1, 2]
    assert [item["is_current"] for item in issue_versions] == [False, True]
    assert issue_versions[0]["packages"][0]["lot_id"] == first["lot_id"]
    assert issue_versions[1]["packages"][0]["lot_id"] == second["lot_id"]
    assert issue_versions[0]["transaction_no"] == issue_versions[1]["transaction_no"]
    assert issue_versions[0]["requested_weight"] == "8.000"
    assert issue_versions[0]["expected_return_weight"] == "2.000"
    assert issue_versions[1]["expected_return_weight"] == "4.000"
    assert issue_versions[0]["packages"][0]["initial_weight"] == "10.000"
    assert issue_versions[1]["replay_run_id"] is not None
    return_versions = versions(client, admin_headers, "replay-return-old")
    assert [item["quantity"] for item in return_versions] == ["2.000", "4.000"]
    assert return_versions[0]["packages"][0]["package_id"] == first["packages"][0]["id"]
    assert return_versions[1]["packages"][0]["package_id"] == second["packages"][0]["id"]
    ledger = client.get(
        "/api/ledger", params={"material_id": material["id"]}, headers=admin_headers
    ).json()
    assert all(item["is_current"] for item in ledger)
    assert len([item for item in ledger if item["request_id"] == "replay-issue-old"]) == 1


def test_recalculated_zero_return_withdraws_current_transactions_but_keeps_audit(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="HISTORY-ZERO")
    original = create_initial(
        client, admin_headers, material["id"], "zero-in-a", "ZERO-A", ["10.000"], ago(hours=10),
        date.today() + timedelta(days=20),
    )
    issue = create_issue(
        client, admin_headers, material["id"], "zero-issue", "8.000", ago(hours=8)
    )
    returned = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "zero-return", "returned_at": ago(hours=7).isoformat()},
        headers=admin_headers,
    )
    assert returned.status_code == 200
    exact = create_initial(
        client, admin_headers, material["id"], "zero-in-exact", "ZERO-EXACT", ["8.000"], ago(hours=11),
        date.today() + timedelta(days=10),
    )
    body = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert body["actual_weight"] == "8.000"
    assert body["expected_return_weight"] == "0.000"
    assert body["returned_weight"] == "0.000"
    assert body["return_order"] is None
    assert body["packages"][0]["lot_id"] == exact["lot_id"]
    assert db_session.get(InventoryPackage, original["packages"][0]["id"]).current_weight == Decimal("10.000")
    current_returns = db_session.scalars(
        select(InventoryTransaction).where(
            InventoryTransaction.return_order_id == returned.json()["return_order"]["id"],
            InventoryTransaction.is_current.is_(True),
        )
    ).all()
    assert current_returns == []
    audit = versions(client, admin_headers, "zero-return")
    assert len(audit) == 1
    assert audit[0]["is_current"] is False
    assert audit[0]["quantity"] == "2.000"
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 1
    assert all(item["transaction_type"] != "RETURN" for item in client.get("/api/ledger", headers=admin_headers).json())


def test_failed_historical_replay_rolls_back_new_order_and_all_versions(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="HISTORY-ROLLBACK")
    stocked = create_initial(
        client, admin_headers, material["id"], "rollback-in", "ROLLBACK", ["10.000"], ago(hours=10)
    )
    issue = create_issue(
        client, admin_headers, material["id"], "rollback-old", "8.000", ago(hours=8)
    )
    before_package = db_session.get(InventoryPackage, stocked["packages"][0]["id"])
    before_weight = before_package.current_weight
    before_versions = db_session.scalar(select(func.count(InventoryTransaction.id)))
    before_runs = db_session.scalar(select(func.count(ReplayRun.id)))
    denied = client.post(
        "/api/issues",
        json={
            "request_id": "rollback-late",
            "material_id": material["id"],
            "requested_weight": "3.000",
            "issued_at": ago(hours=9).isoformat(),
        },
        headers=admin_headers,
    )
    assert denied.status_code == 409
    assert db_session.scalar(
        select(func.count(IssueOrder.id)).where(IssueOrder.request_id == "rollback-late")
    ) == 0
    assert db_session.scalar(select(func.count(InventoryTransaction.id))) == before_versions
    assert db_session.scalar(select(func.count(ReplayRun.id))) == before_runs
    db_session.expire_all()
    assert db_session.get(InventoryPackage, stocked["packages"][0]["id"]).current_weight == before_weight
    assert len(versions(client, admin_headers, "rollback-old")) == 1
    assert client.get(f"/api/issues/{issue['id']}", headers=admin_headers).status_code == 200


def test_historical_times_idempotency_and_ordering_validation(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="HISTORY-TIME")
    naive = ago(hours=10).replace(tzinfo=None, microsecond=0)
    stocked = create_initial(
        client, admin_headers, material["id"], "time-in", "TIME", ["10.000"], ago(hours=10)
    )
    issue_payload = {
        "request_id": "time-issue",
        "material_id": material["id"],
        "requested_weight": "8.000",
        "issued_at": naive.replace(tzinfo=None).isoformat(),
    }
    # The same naive value is interpreted in APP_TIMEZONE and is before the existing inbound only by microseconds.
    issue_payload["issued_at"] = ago(hours=8).replace(tzinfo=None, microsecond=0).isoformat()
    created = client.post("/api/issues", json=issue_payload, headers=admin_headers)
    assert created.status_code == 201, created.text
    transaction = db_session.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.request_id == "time-issue",
            InventoryTransaction.is_current.is_(True),
        )
    )
    expected = datetime.fromisoformat(issue_payload["issued_at"]).replace(tzinfo=TZ)
    assert transaction.occurred_at == expected.astimezone(ZoneInfo("UTC"))
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(InventoryTransaction.request_id == "time-issue")
    ) == 1
    retry = client.post("/api/issues", json=issue_payload, headers=admin_headers)
    assert retry.status_code == 201
    assert len(versions(client, admin_headers, "time-issue")) == 1
    conflict = client.post(
        "/api/issues",
        json=dict(issue_payload, issued_at=ago(hours=7).isoformat()),
        headers=admin_headers,
    )
    assert conflict.status_code == 409
    early_return = client.post(
        f"/api/issues/{created.json()['id']}/return",
        json={"request_id": "time-return-early", "returned_at": ago(hours=9).isoformat()},
        headers=admin_headers,
    )
    assert early_return.status_code == 400
    future_issue = client.post(
        "/api/issues",
        json=dict(issue_payload, request_id="time-future", issued_at=(datetime.now(TZ) + timedelta(hours=1)).isoformat()),
        headers=admin_headers,
    )
    assert future_issue.status_code == 400
    # 退料时间最晚可登记到原领用时间的次日；超过次日仍然拒绝。
    beyond_next_day = client.post(
        f"/api/issues/{created.json()['id']}/return",
        json={
            "request_id": "time-return-beyond-next-day",
            "returned_at": (ago(hours=8) + timedelta(days=2)).isoformat(),
        },
        headers=admin_headers,
    )
    assert beyond_next_day.status_code == 400
    future_inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"], "time-in-future", "TIME-FUTURE",
            received_at=(datetime.now(TZ) + timedelta(hours=1)).isoformat(),
        ),
        headers=admin_headers,
    )
    assert future_inbound.status_code == 400
    assert db_session.get(InventoryPackage, stocked["packages"][0]["id"]) is not None


def test_sample_before_inbound_and_future_sample_are_rejected(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="HISTORY-SAMPLE-TIME")
    received_at = ago(hours=5)
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"], "sample-time-in", "SAMPLE-TIME", received_at=received_at.isoformat()
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    body = inbound.json()
    early = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json={"request_id": "sample-time-early", "package_id": body["packages"][0]["id"], "sampled_at": ago(hours=6).isoformat()},
        headers=admin_headers,
    )
    assert early.status_code == 400
    future = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json={"request_id": "sample-time-future", "package_id": body["packages"][0]["id"], "sampled_at": (datetime.now(TZ) + timedelta(hours=1)).isoformat()},
        headers=admin_headers,
    )
    assert future.status_code == 400
    assert db_session.scalar(select(func.count(SampleRecord.id))) == 0


def test_expired_return_derivation_is_not_duplicated_by_later_replay(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="HISTORY-EXPIRED")
    stocked = create_initial(
        client, admin_headers, material["id"], "expired-replay-in", "EXPIRED-REPLAY", ["10.000"], ago(days=4),
        date.today() + timedelta(days=30),
    )
    issue = create_issue(
        client, admin_headers, material["id"], "expired-replay-issue", "8.000", ago(days=3)
    )
    from app.models import InventoryLot

    lot = db_session.get(InventoryLot, stocked["lot_id"])
    lot.expiry_date = ago(days=2).date() - timedelta(days=1)
    db_session.commit()
    returned = client.post(
        f"/api/issues/{issue['id']}/return",
        json={"request_id": "expired-replay-return", "returned_at": ago(days=1).isoformat()},
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    derived = db_session.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.return_order_id == returned.json()["return_order"]["id"],
            InventoryTransaction.transaction_type == TransactionType.EXPIRED,
        )
    )
    derived_request = derived.request_id
    assert len(versions(client, admin_headers, derived_request)) == 1
    create_initial(
        client, admin_headers, material["id"], "expired-replay-trigger", "EXPIRED-TRIGGER", ["5.000"], ago(hours=1)
    )
    audit = versions(client, admin_headers, derived_request)
    assert len(audit) == 1
    assert audit[0]["is_current"] is True
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.request_id == derived_request,
            InventoryTransaction.is_current.is_(True),
        )
    ) == 1


def test_historical_preview_and_initial_opened_state_survive_replay(
    client, admin_headers, material_factory
):
    material = material_factory(code="HISTORY-PREVIEW")
    first = create_initial(
        client, admin_headers, material["id"], "preview-in-a", "PREVIEW-A", ["10.000"], ago(hours=10),
        date.today() + timedelta(days=10),
    )
    issue_time = ago(hours=8)
    create_issue(client, admin_headers, material["id"], "preview-issue", "8.000", issue_time)
    before = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "1.000", "issued_at": ago(hours=9).isoformat()},
        headers=admin_headers,
    )
    assert before.status_code == 200, before.text
    assert before.json()["total_available_weight"] == "10.000"
    after = client.post(
        "/api/issues/preview",
        json={"material_id": material["id"], "requested_weight": "1.000", "issued_at": ago(hours=7).isoformat()},
        headers=admin_headers,
    )
    assert after.json()["total_available_weight"] == "0.000"
    create_initial(
        client, admin_headers, material["id"], "preview-in-b", "PREVIEW-B", ["6.000"], ago(hours=6)
    )
    detail = client.get(f"/api/lots/{first['lot_id']}", headers=admin_headers).json()
    assert detail["packages"][0]["opened"] is True
    assert detail["packages"][0]["status"] == PackageStatus.ISSUED.value


def test_backfilled_issue_before_recorded_sample_shifts_sample_time(
    client, admin_headers, material_factory
):
    material = material_factory(code="HISTORY-SAMPLE-SHIFT")
    received_at = ago(hours=10)
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "shift-in",
            "SHIFT-LOT",
            package_weight="165.000",
            package_count=2,
            received_at=received_at.isoformat(),
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json={"request_id": "shift-sample", "package_id": body["packages"][0]["id"]},
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    original_sampled_at = datetime.fromisoformat(sampled.json()["sample"]["sampled_at"])

    issue_time = ago(hours=5)
    preview = client.post(
        "/api/issues/preview",
        json={
            "material_id": material["id"],
            "requested_weight": "10.000",
            "issued_at": issue_time.isoformat(),
        },
        headers=admin_headers,
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["can_issue"] is True
    assert preview.json()["total_available_weight"] == "329.940"
    assert len(preview.json()["sample_adjustments"]) == 1

    created = client.post(
        "/api/issues",
        json={
            "request_id": "shift-issue",
            "material_id": material["id"],
            "requested_weight": "10.000",
            "issued_at": issue_time.isoformat(),
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["actual_weight"] == "164.940"
    adjustment = payload["sample_adjustments"][0]
    assert adjustment["lot_number"] == "SHIFT-LOT"
    assert datetime.fromisoformat(
        adjustment["previous_sampled_at"]
    ) == original_sampled_at
    adjusted = datetime.fromisoformat(adjustment["adjusted_sampled_at"])
    assert received_at < adjusted < issue_time

    detail = client.get(f"/api/inbounds/{body['id']}", headers=admin_headers).json()
    assert datetime.fromisoformat(detail["sample"]["sampled_at"]) == adjusted
    sample_versions = versions(client, admin_headers, "shift-sample")
    assert [item["version_no"] for item in sample_versions] == [1, 2]
    assert sample_versions[0]["is_current"] is False
    assert sample_versions[1]["occurred_at"] == adjustment["adjusted_sampled_at"]
    assert sample_versions[0]["occurred_at"] == adjustment["previous_sampled_at"]


def test_manual_historical_expiry_time_is_versioned_and_idempotent(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="HISTORY-MANUAL-EXPIRY")
    stocked = create_initial(
        client,
        admin_headers,
        material["id"],
        "manual-history-in",
        "MANUAL-HISTORY",
        ["10.000"],
        ago(days=5),
        date.today() - timedelta(days=2),
    )
    expired_at = ago(days=1).replace(microsecond=0)
    payload = {
        "request_id": "manual-history-expire",
        "expired_at": expired_at.isoformat(),
        "remark": "历史过期",
    }
    response = client.post(
        f"/api/lots/{stocked['lot_id']}/expire", json=payload, headers=admin_headers
    )
    assert response.status_code == 200, response.text
    transaction = db_session.scalar(
        select(InventoryTransaction).where(
            InventoryTransaction.request_id == "manual-history-expire"
        )
    )
    assert transaction.occurred_at == expired_at.astimezone(ZoneInfo("UTC"))
    assert transaction.quantity == Decimal("10.000")
    assert db_session.get(InventoryPackage, stocked["packages"][0]["id"]).status == PackageStatus.EXPIRED
    retry = client.post(
        f"/api/lots/{stocked['lot_id']}/expire", json=payload, headers=admin_headers
    )
    assert retry.status_code == 200
    assert len(versions(client, admin_headers, "manual-history-expire")) == 1
    conflict = client.post(
        f"/api/lots/{stocked['lot_id']}/expire",
        json=dict(payload, expired_at=ago(hours=12).isoformat()),
        headers=admin_headers,
    )
    assert conflict.status_code == 409
    future = client.post(
        f"/api/lots/{stocked['lot_id']}/expire",
        json={
            "request_id": "manual-history-future",
            "expired_at": (datetime.now(TZ) + timedelta(hours=1)).isoformat(),
        },
        headers=admin_headers,
    )
    assert future.status_code == 400
