from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import (
    BusinessEditLog,
    InventoryPackage,
    InventoryTransaction,
    IssueOrder,
    ReturnOrder,
    TransactionType,
)


TZ = ZoneInfo("Asia/Shanghai")


def ago(**kwargs) -> datetime:
    return datetime.now(TZ) - timedelta(**kwargs)


def expiry_date(days: int = 180) -> str:
    return (datetime.now(TZ).date() + timedelta(days=days)).isoformat()


def inbound_payload(material_id: int, request_id: str, lot_number: str, **overrides):
    payload = {
        "request_id": request_id,
        "material_id": material_id,
        "lot_number": lot_number,
        "supplier": "验证供应商",
        "expiry_date": expiry_date(),
        "received_at": ago(hours=6).isoformat(),
        "package_weight": "165.000",
        "package_count": 2,
    }
    payload.update(overrides)
    return payload


def create_chain(
    client,
    headers,
    material_id: int,
    prefix: str,
    *,
    package_count: int = 2,
    requested_weight: str = "30.000",
    with_issue: bool = True,
    with_return: bool = True,
):
    inbound_response = client.post(
        "/api/inbounds",
        json=inbound_payload(
            material_id, f"{prefix}-in", f"LOT-{prefix}", package_count=package_count
        ),
        headers=headers,
    )
    assert inbound_response.status_code == 201, inbound_response.text
    inbound = inbound_response.json()
    sample_response = client.post(
        f"/api/inbounds/{inbound['id']}/sample",
        json={
            "request_id": f"{prefix}-sample",
            "package_id": inbound["packages"][0]["id"],
            "sampled_at": ago(hours=5).isoformat(),
        },
        headers=headers,
    )
    assert sample_response.status_code == 200, sample_response.text
    sampled = sample_response.json()
    issue = None
    returned = None
    if with_issue:
        issue_response = client.post(
            "/api/issues",
            json={
                "request_id": f"{prefix}-issue",
                "material_id": material_id,
                "requested_weight": requested_weight,
                "issued_at": ago(hours=4).isoformat(),
            },
            headers=headers,
        )
        assert issue_response.status_code == 201, issue_response.text
        issue = issue_response.json()
        if with_return:
            return_response = client.post(
                f"/api/issues/{issue['id']}/return",
                json={
                    "request_id": f"{prefix}-return",
                    "returned_at": ago(hours=3).isoformat(),
                },
                headers=headers,
            )
            assert return_response.status_code == 200, return_response.text
            returned = return_response.json()
    return inbound, sampled, issue, returned


def test_inbound_edit_updates_quantity_and_business_time(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="EDIT-INBOUND")
    inbound, _sampled, _issue, _returned = create_chain(
        client, admin_headers, material["id"], "ein"
    )

    response = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "ein-edit-1",
            "reason": "录入错误：实际只有一桶",
            "package_count": 1,
            "received_at": ago(hours=7).isoformat(),
        },
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["package_count"] == 1
    assert body["total_weight"] == "165.000"
    assert body["order_no"] == inbound["order_no"]
    assert body["request_id"] == inbound["request_id"]

    retired = db_session.scalar(
        select(InventoryPackage).where(
            InventoryPackage.lot_id == body["lot_id"],
            InventoryPackage.package_no == 2,
        )
    )
    assert retired is not None
    assert retired.is_retired is True
    assert retired.current_weight == Decimal("0.000")

    versions = list(
        db_session.scalars(
            select(InventoryTransaction)
            .where(
                InventoryTransaction.inbound_order_id == inbound["id"],
                InventoryTransaction.transaction_type == TransactionType.INBOUND,
            )
            .order_by(InventoryTransaction.version_no)
        ).all()
    )
    assert [item.version_no for item in versions] == [1, 2]
    assert [item.is_current for item in versions] == [False, True]
    assert versions[0].transaction_no == versions[1].transaction_no
    assert versions[1].quantity == Decimal("165.000")

    log = db_session.scalar(
        select(BusinessEditLog).where(BusinessEditLog.request_id == "ein-edit-1")
    )
    assert log is not None
    assert log.entity_type == "INBOUND"
    assert log.reason == "录入错误：实际只有一桶"
    assert log.replay_run_id is not None


def test_sample_edit_updates_weight_and_time(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="EDIT-SAMPLE")
    inbound, sampled, _issue, _returned = create_chain(
        client, admin_headers, material["id"], "esa", with_issue=False
    )
    sample = sampled["sample"]

    response = client.patch(
        f"/api/inbounds/samples/{sample['id']}",
        json={
            "request_id": "esa-edit-1",
            "reason": "取样量录入错误",
            "sample_weight": "0.100",
            "sampled_at": ago(hours=5, minutes=30).isoformat(),
        },
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sample"]["sample_weight"] == "0.100"
    package = next(item for item in body["packages"] if item["id"] == sample["package_id"])
    assert package["current_weight"] == "164.900"

    versions = list(
        db_session.scalars(
            select(InventoryTransaction)
            .where(
                InventoryTransaction.sample_record_id == sample["id"],
                InventoryTransaction.transaction_type == TransactionType.SAMPLE,
            )
            .order_by(InventoryTransaction.version_no)
        ).all()
    )
    assert [item.version_no for item in versions] == [1, 2]
    assert versions[1].quantity == Decimal("0.100")


def test_issue_edit_rejects_demand_change_after_return(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="EDIT-ISSUE-GUARD")
    _inbound, _sampled, issue, _returned = create_chain(
        client, admin_headers, material["id"], "eig"
    )

    response = client.patch(
        f"/api/issues/{issue['id']}",
        json={
            "request_id": "eig-edit-1",
            "reason": "需求量录入错误",
            "requested_weight": "40.000",
        },
        headers=admin_headers,
    )
    assert response.status_code == 409, response.text
    assert db_session.get(IssueOrder, issue["id"]).requested_weight == Decimal("30.000")
    assert (
        db_session.scalar(
            select(BusinessEditLog).where(BusinessEditLog.request_id == "eig-edit-1")
        )
        is None
    )


def test_issue_edit_allows_business_time_change_after_return(
    client, admin_headers, material_factory
):
    material = material_factory(code="EDIT-ISSUE-TIME")
    _inbound, _sampled, issue, _returned = create_chain(
        client, admin_headers, material["id"], "eit"
    )

    response = client.patch(
        f"/api/issues/{issue['id']}",
        json={
            "request_id": "eit-edit-1",
            "reason": "领用时间登记晚了",
            "issued_at": ago(hours=4, minutes=30).isoformat(),
        },
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CLOSED"


def test_return_edit_only_changes_time(client, admin_headers, material_factory):
    material = material_factory(code="EDIT-RETURN")
    _inbound, _sampled, issue, returned = create_chain(
        client, admin_headers, material["id"], "ere"
    )
    return_order = returned["return_order"]

    rejected = client.patch(
        f"/api/returns/{return_order['id']}",
        json={
            "request_id": "ere-edit-bad",
            "reason": "尝试改数量",
            "returned_at": ago(hours=2).isoformat(),
            "return_weight": "10.000",
        },
        headers=admin_headers,
    )
    assert rejected.status_code == 400, rejected.text
    assert "原料退料数量由系统计算，不可手改" in rejected.json()["detail"]

    response = client.patch(
        f"/api/returns/{return_order['id']}",
        json={
            "request_id": "ere-edit-1",
            "reason": "退料时间登记晚了",
            "returned_at": ago(hours=2).isoformat(),
        },
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == issue["id"]
    assert body["return_order"]["return_weight"] == return_order["return_weight"]


def test_return_edit_allows_next_day_and_rejects_beyond(
    client, admin_headers, material_factory
):
    material = material_factory(code="EDIT-RETURN-NEXTDAY")
    _inbound, _sampled, issue, returned = create_chain(
        client, admin_headers, material["id"], "ern"
    )
    return_order = returned["return_order"]
    # 以单据实际领用时间为准，避免测试时刻与建单时刻的毫秒差导致“次日”越界。
    issued_at = datetime.fromisoformat(issue["issued_at"])

    beyond = client.patch(
        f"/api/returns/{return_order['id']}",
        json={
            "request_id": "ern-edit-beyond",
            "reason": "超过领用次日",
            "returned_at": (issued_at + timedelta(days=2)).isoformat(),
        },
        headers=admin_headers,
    )
    assert beyond.status_code == 400, beyond.text

    allowed = client.patch(
        f"/api/returns/{return_order['id']}",
        json={
            "request_id": "ern-edit-nextday",
            "reason": "登记到领用次日",
            "returned_at": (issued_at + timedelta(days=1)).isoformat(),
        },
        headers=admin_headers,
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["return_order"]["return_weight"] == return_order["return_weight"]


def test_inbound_edit_updates_lot_number_dates_and_replays_downstream(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="EDIT-INBOUND-INFO")
    inbound, _sampled, issue, returned = create_chain(
        client, admin_headers, material["id"], "einfo"
    )
    new_production = (datetime.now(TZ).date() - timedelta(days=10)).isoformat()
    new_expiry = (datetime.now(TZ).date() + timedelta(days=90)).isoformat()
    response = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "einfo-edit-1",
            "reason": "批号与日期录入错误",
            "lot_number": "LOT-EINFO-CORRECTED",
            "supplier": "更正后供应商",
            "production_date": new_production,
            "expiry_date": new_expiry,
            "received_at": ago(hours=7).isoformat(),
        },
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lot_number"] == "LOT-EINFO-CORRECTED"
    assert body["supplier"] == "更正后供应商"
    assert body["production_date"] == new_production
    assert body["expiry_date"] == new_expiry
    assert body["package_count"] == 2

    refreshed_issue = client.get(
        f"/api/issues/{issue['id']}", headers=admin_headers
    ).json()
    assert refreshed_issue["packages"][0]["lot_number"] == "LOT-EINFO-CORRECTED"
    assert (
        refreshed_issue["return_order"]["lot_number"] == "LOT-EINFO-CORRECTED"
    )
    assert refreshed_issue["return_order"]["id"] == returned["return_order"]["id"]

    log = db_session.scalar(
        select(BusinessEditLog).where(BusinessEditLog.request_id == "einfo-edit-1")
    )
    assert log is not None
    assert '"lot_number": "LOT-EINFO-CORRECTED"' in (log.after_data or "")
    assert '"supplier": "更正后供应商"' in (log.after_data or "")
    assert new_expiry in (log.after_data or "")

    cleared = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "einfo-edit-clear-production",
            "reason": "清除生产日期",
            "production_date": None,
        },
        headers=admin_headers,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["production_date"] is None
    assert cleared.json()["expiry_date"] == new_expiry

    other = client.post(
        "/api/inbounds",
        json=inbound_payload(
            material["id"],
            "einfo-other",
            "LOT-EINFO-OTHER",
            received_at=ago(hours=1).isoformat(),
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert other.status_code == 201, other.text
    same_lot = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "einfo-edit-duplicate",
            "reason": "同批号再次购买更正",
            "lot_number": "LOT-EINFO-OTHER",
        },
        headers=admin_headers,
    )
    assert same_lot.status_code == 200, same_lot.text
    assert same_lot.json()["lot_number"] == "LOT-EINFO-OTHER"
    assert same_lot.json()["lot_id"] != other.json()["lot_id"]

    bad_dates = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "einfo-edit-bad-dates",
            "reason": "日期顺序错误",
            "production_date": new_expiry,
            "expiry_date": new_production,
        },
        headers=admin_headers,
    )
    assert bad_dates.status_code in (400, 422)



def test_edit_requires_reason_and_is_idempotent(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="EDIT-IDEMPOTENT")
    inbound, _sampled, _issue, _returned = create_chain(
        client, admin_headers, material["id"], "eid", with_issue=False
    )

    missing_reason = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={"request_id": "eid-edit-0", "package_weight": "160.000"},
        headers=admin_headers,
    )
    assert missing_reason.status_code == 422, missing_reason.text

    payload = {
        "request_id": "eid-edit-1",
        "reason": "规格录入错误",
        "package_weight": "160.000",
    }
    first = client.patch(f"/api/inbounds/{inbound['id']}", json=payload, headers=admin_headers)
    assert first.status_code == 200, first.text
    assert first.json()["package_weight"] == "160.000"

    repeated = client.patch(
        f"/api/inbounds/{inbound['id']}", json=payload, headers=admin_headers
    )
    assert repeated.status_code == 200, repeated.text
    logs = list(
        db_session.scalars(
            select(BusinessEditLog).where(BusinessEditLog.request_id == "eid-edit-1")
        ).all()
    )
    assert len(logs) == 1

    conflict = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "eid-edit-1",
            "reason": "同一标识改了别的内容",
            "package_weight": "150.000",
        },
        headers=admin_headers,
    )
    assert conflict.status_code == 409, conflict.text


def test_edit_rolls_back_when_replay_rejects(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="EDIT-ROLLBACK")
    _inbound, _sampled, issue, _returned = create_chain(
        client, admin_headers, material["id"], "erb", with_return=False
    )

    response = client.patch(
        f"/api/issues/{issue['id']}",
        json={
            "request_id": "erb-edit-1",
            "reason": "需求量录入错误",
            "requested_weight": "9999.000",
        },
        headers=admin_headers,
    )
    assert response.status_code == 409, response.text
    assert db_session.get(IssueOrder, issue["id"]).requested_weight == Decimal("30.000")
    assert (
        db_session.scalar(
            select(BusinessEditLog).where(BusinessEditLog.request_id == "erb-edit-1")
        )
        is None
    )


def test_edit_respects_role_permissions(
    client, role_headers, material_factory, admin_headers
):
    material = material_factory(code="EDIT-ROLES")
    inbound, sampled, _issue, _returned = create_chain(
        client, admin_headers, material["id"], "ero", with_issue=False
    )

    forbidden_inbound = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "ero-edit-1",
            "reason": "越权测试",
            "package_weight": "160.000",
        },
        headers=role_headers["sampler"],
    )
    assert forbidden_inbound.status_code == 403, forbidden_inbound.text

    forbidden_sample = client.patch(
        f"/api/inbounds/samples/{sampled['sample']['id']}",
        json={
            "request_id": "ero-edit-2",
            "reason": "越权测试",
            "sample_weight": "0.100",
        },
        headers=role_headers["warehouse"],
    )
    assert forbidden_sample.status_code == 403, forbidden_sample.text

    allowed = client.patch(
        f"/api/inbounds/{inbound['id']}",
        json={
            "request_id": "ero-edit-3",
            "reason": "仓库更正规格",
            "package_weight": "160.000",
        },
        headers=role_headers["warehouse"],
    )
    assert allowed.status_code == 200, allowed.text
