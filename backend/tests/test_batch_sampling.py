from datetime import date, timedelta

from sqlalchemy import func, select

from app.models.transaction import SampleRecord
from tests.test_inbounds import make_inbound_payload


def _pending_inbound(
    client,
    headers,
    material_id: int,
    prefix: str,
    lot_number: str,
    package_weight: str = "25.000",
    package_count: int = 1,
):
    response = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material_id,
            prefix + "-inbound",
            lot_number,
            package_weight=package_weight,
            package_count=package_count,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "PENDING_SAMPLE"
    return body


def test_batch_sampling_commit_and_idempotency(
    client, admin_headers, role_headers, material_factory, db_session
):
    raw = material_factory(code="BATCH-SAMPLE-RAW", name="批量取样原料")
    packaging = material_factory(
        code="BATCH-SAMPLE-PKG",
        name="批量取样包材",
        material_category="PACKAGING",
        packaging_kind="INNER",
    )
    raw_in = _pending_inbound(
        client,
        admin_headers,
        raw["id"],
        "batch-sample-raw",
        "BATCH-SAMPLE-RAW-LOT",
        package_weight="25.000",
        package_count=2,
    )
    pkg_in = _pending_inbound(
        client,
        admin_headers,
        packaging["id"],
        "batch-sample-pkg",
        "BATCH-SAMPLE-PKG-LOT",
        package_weight="10.000",
        package_count=1,
    )
    sampled_at = "2026-12-23T10:00:00+08:00"
    payload = {
        "batch_id": "sample-batch-1",
        "operator_name": "张三",
        "remark": "批量取样测试",
        "items": [
            {
                "inbound_id": raw_in["id"],
                "request_id": "BATCH-SAMPLE-1-RAW",
                "package_id": raw_in["packages"][0]["id"],
                "sample_weight": "0.060",
                "sampled_at": sampled_at,
            },
            {
                "inbound_id": pkg_in["id"],
                "request_id": "BATCH-SAMPLE-1-PKG",
                "package_id": pkg_in["packages"][0]["id"],
                "sample_weight": "2",
                "sampled_at": sampled_at,
            },
        ],
    }
    response = client.post(
        "/api/inbounds/samples/batch", json=payload, headers=admin_headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_rows"] == 2
    assert all(row["existing"] is False for row in body["rows"])
    assert body["rows"][0]["inbound_order_no"] == raw_in["order_no"]
    assert body["rows"][0]["lot_number"] == "BATCH-SAMPLE-RAW-LOT"
    assert body["rows"][1]["material_name"] == "批量取样包材"

    raw_after = client.get(
        f"/api/inbounds/{raw_in['id']}", headers=admin_headers
    ).json()
    assert raw_after["status"] == "COMPLETED"
    assert raw_after["sample"]["sample_weight"] == "0.060"
    assert raw_after["sample"]["operator_name"] == "张三"
    assert raw_after["sample"]["remark"] == "批量取样测试"
    assert raw_after["packages"][0]["current_weight"] == "24.940"
    assert raw_after["packages"][0]["opened"] is True
    pkg_after = client.get(
        f"/api/inbounds/{pkg_in['id']}", headers=admin_headers
    ).json()
    assert pkg_after["status"] == "COMPLETED"
    assert pkg_after["sample"]["sample_weight"] == "2.000"
    assert pkg_after["packages"][0]["current_weight"] == "10.000"
    assert pkg_after["packages"][0]["opened"] is False
    assert db_session.scalar(select(func.count(SampleRecord.id))) == 2

    retry = client.post(
        "/api/inbounds/samples/batch", json=payload, headers=admin_headers
    )
    assert retry.status_code == 200, retry.text
    assert all(row["existing"] is True for row in retry.json()["rows"])
    assert db_session.scalar(select(func.count(SampleRecord.id))) == 2

    for role in ("viewer", "production"):
        denied = client.post(
            "/api/inbounds/samples/batch", json=payload, headers=role_headers[role]
        )
        assert denied.status_code == 403


def test_batch_sampling_rolls_back_when_any_item_invalid(
    client, admin_headers, material_factory
):
    first = material_factory(code="BATCH-SAMPLE-RB1", name="批量取样回滚1")
    second = material_factory(code="BATCH-SAMPLE-RB2", name="批量取样回滚2")
    first_in = _pending_inbound(
        client, admin_headers, first["id"], "batch-sample-rb1", "BATCH-SAMPLE-RB1-LOT"
    )
    second_in = _pending_inbound(
        client, admin_headers, second["id"], "batch-sample-rb2", "BATCH-SAMPLE-RB2-LOT"
    )
    payload = {
        "batch_id": "sample-batch-rb",
        "items": [
            {
                "inbound_id": first_in["id"],
                "request_id": "BATCH-SAMPLE-RB-1",
                "package_id": first_in["packages"][0]["id"],
                "sample_weight": "0.060",
                "sampled_at": "2026-12-23T10:00:00+08:00",
            },
            {
                "inbound_id": second_in["id"],
                "request_id": "BATCH-SAMPLE-RB-2",
                "package_id": second_in["packages"][0]["id"],
                "sample_weight": "30.000",
                "sampled_at": "2026-12-23T10:00:00+08:00",
            },
        ],
    }
    failed = client.post(
        "/api/inbounds/samples/batch", json=payload, headers=admin_headers
    )
    assert failed.status_code == 400, failed.text
    detail = failed.json()["detail"]
    assert "第 2 行" in detail
    assert "回滚" in detail
    first_after = client.get(
        f"/api/inbounds/{first_in['id']}", headers=admin_headers
    ).json()
    assert first_after["status"] == "PENDING_SAMPLE"
    assert first_after["sample"] is None
    second_after = client.get(
        f"/api/inbounds/{second_in['id']}", headers=admin_headers
    ).json()
    assert second_after["status"] == "PENDING_SAMPLE"

    payload["items"][1]["sample_weight"] = "0.060"
    fixed = client.post(
        "/api/inbounds/samples/batch", json=payload, headers=admin_headers
    )
    assert fixed.status_code == 200, fixed.text
    assert fixed.json()["total_rows"] == 2

    duplicate = {
        "batch_id": "sample-batch-dup",
        "items": [
            {
                "inbound_id": first_in["id"],
                "request_id": "BATCH-SAMPLE-DUP-1",
                "package_id": first_in["packages"][0]["id"],
            },
            {
                "inbound_id": first_in["id"],
                "request_id": "BATCH-SAMPLE-DUP-2",
                "package_id": first_in["packages"][0]["id"],
            },
        ],
    }
    rejected = client.post(
        "/api/inbounds/samples/batch", json=duplicate, headers=admin_headers
    )
    assert rejected.status_code == 400
    assert "同一入库单不能重复提交" in rejected.json()["detail"]
