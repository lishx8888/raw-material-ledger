from datetime import date, timedelta

from sqlalchemy import func, select

from app.models import ReturnOrder
from tests.issue_helpers import create_sampled_lot, issue_payload
from tests.test_inbounds import make_inbound_payload


def _issue_packaging(
    client, admin_headers, material_factory, code: str, request_prefix: str
):
    packaging = material_factory(
        code=code,
        name=code + "包材",
        material_category="PACKAGING",
        packaging_kind="INNER",
    )
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            packaging["id"],
            request_prefix + "-inbound",
            code + "-LOT",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": request_prefix + "-sample",
            "package_id": inbound_body["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    issue = client.post(
        "/api/issues",
        json=issue_payload(packaging["id"], request_prefix + "-issue", "2.000"),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    return issue.json()


def test_batch_return_commits_all_and_is_idempotent(
    client, admin_headers, material_factory, db_session
):
    raw = material_factory(code="BATCH-RET-RAW", name="批量退料原料")
    create_sampled_lot(
        client,
        admin_headers,
        raw["id"],
        "batch-ret-raw",
        "BATCH-RET-RAW-LOT",
        actual_weight="8.000",
    )
    raw_issue = client.post(
        "/api/issues",
        json=issue_payload(raw["id"], "batch-ret-raw-issue", "4.000"),
        headers=admin_headers,
    )
    assert raw_issue.status_code == 201, raw_issue.text
    raw_issue_body = raw_issue.json()
    pkg_issue_body = _issue_packaging(
        client, admin_headers, material_factory, "BATCH-RET-PKG", "batch-ret-pkg"
    )

    payload = {
        "batch_id": "batch-return-1",
        "remark": "批量退料测试",
        "items": [
            {
                "issue_id": raw_issue_body["id"],
                "request_id": "BATCH-RET-1-RAW",
            },
            {
                "issue_id": pkg_issue_body["id"],
                "request_id": "BATCH-RET-1-PKG",
                "return_weight": "7.000",
            },
        ],
    }
    returned = client.post("/api/returns/batch", json=payload, headers=admin_headers)
    assert returned.status_code == 200, returned.text
    body = returned.json()
    assert body["total_rows"] == 2
    assert all(row["existing"] is False for row in body["rows"])
    assert all(row["return_order_no"].startswith("RET") for row in body["rows"])
    assert body["rows"][0]["issue_order_no"] == raw_issue_body["order_no"]
    assert body["rows"][1]["issue_order_no"] == pkg_issue_body["order_no"]

    raw_after = client.get(
        f"/api/issues/{raw_issue_body['id']}", headers=admin_headers
    ).json()
    assert raw_after["status"] == "CLOSED"
    assert raw_after["return_order"]["return_weight"] == "3.940"
    pkg_after = client.get(
        f"/api/issues/{pkg_issue_body['id']}", headers=admin_headers
    ).json()
    assert pkg_after["status"] == "CLOSED"
    assert pkg_after["return_order"]["return_weight"] == "7.000"
    assert pkg_after["return_order"]["returned_package"]["current_weight"] == "7.000"
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 2

    retry = client.post("/api/returns/batch", json=payload, headers=admin_headers)
    assert retry.status_code == 200, retry.text
    assert all(row["existing"] is True for row in retry.json()["rows"])
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 2


def test_batch_return_rolls_back_when_any_item_invalid(
    client, admin_headers, material_factory, db_session
):
    raw = material_factory(code="BATCH-RB-RAW", name="批量回滚原料")
    create_sampled_lot(
        client,
        admin_headers,
        raw["id"],
        "batch-rb-raw",
        "BATCH-RB-RAW-LOT",
        actual_weight="8.000",
    )
    raw_issue = client.post(
        "/api/issues",
        json=issue_payload(raw["id"], "batch-rb-raw-issue", "4.000"),
        headers=admin_headers,
    ).json()
    pkg_issue = _issue_packaging(
        client, admin_headers, material_factory, "BATCH-RB-PKG", "batch-rb-pkg"
    )

    payload = {
        "batch_id": "batch-return-rb",
        "remark": "整批回滚测试",
        "items": [
            {"issue_id": raw_issue["id"], "request_id": "BATCH-RB-RAW"},
            {
                "issue_id": pkg_issue["id"],
                "request_id": "BATCH-RB-PKG",
                "return_weight": "9.000",
            },
        ],
    }
    failed = client.post("/api/returns/batch", json=payload, headers=admin_headers)
    assert failed.status_code == 400, failed.text
    detail = failed.json()["detail"]
    assert "第 2 行" in detail
    assert "回滚" in detail
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 0
    raw_after = client.get(
        f"/api/issues/{raw_issue['id']}", headers=admin_headers
    ).json()
    assert raw_after["status"] == "ISSUED"
    assert raw_after["return_order"] is None

    payload["items"][1]["return_weight"] = "8.000"
    fixed = client.post("/api/returns/batch", json=payload, headers=admin_headers)
    assert fixed.status_code == 200, fixed.text
    assert db_session.scalar(select(func.count(ReturnOrder.id))) == 2


def test_batch_return_permissions_and_duplicate_issue_rejected(
    client, admin_headers, role_headers, material_factory
):
    raw = material_factory(code="BATCH-PERM-RAW", name="批量权限原料")
    create_sampled_lot(
        client,
        admin_headers,
        raw["id"],
        "batch-perm-raw",
        "BATCH-PERM-RAW-LOT",
        actual_weight="8.000",
    )
    issue = client.post(
        "/api/issues",
        json=issue_payload(raw["id"], "batch-perm-issue", "4.000"),
        headers=role_headers["production"],
    ).json()
    payload = {
        "batch_id": "batch-return-perm",
        "items": [
            {"issue_id": issue["id"], "request_id": "BATCH-PERM-1"},
        ],
    }
    for role in ("production", "sampler", "viewer"):
        denied = client.post(
            "/api/returns/batch", json=payload, headers=role_headers[role]
        )
        assert denied.status_code == 403, denied.text

    duplicate = {
        "batch_id": "batch-return-dup",
        "items": [
            {"issue_id": issue["id"], "request_id": "BATCH-DUP-1"},
            {"issue_id": issue["id"], "request_id": "BATCH-DUP-2"},
        ],
    }
    rejected = client.post(
        "/api/returns/batch", json=duplicate, headers=admin_headers
    )
    assert rejected.status_code == 400
    assert "同一领用单不能重复提交" in rejected.json()["detail"]

    missing = client.post(
        "/api/returns/batch",
        json={
            "batch_id": "batch-return-missing",
            "items": [
                {"issue_id": issue["id"], "request_id": "BATCH-MISS-1"},
                {"issue_id": 999999, "request_id": "BATCH-MISS-2"},
            ],
        },
        headers=admin_headers,
    )
    assert missing.status_code == 400
    assert "第 2 行" in missing.json()["detail"]
    assert "回滚" in missing.json()["detail"]
    issue_after = client.get(f"/api/issues/{issue['id']}", headers=admin_headers).json()
    assert issue_after["status"] == "ISSUED"
