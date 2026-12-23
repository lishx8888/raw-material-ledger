from datetime import date, timedelta

from sqlalchemy import func, select

from app.models import InventoryTransaction, SampleRecord, SystemConfig, TransactionType
from tests.test_inbounds import make_inbound_payload


def test_full_package_sample_only_deducts_selected_package(
    client, admin_headers, material_factory
):
    material = material_factory()
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(material["id"], "in-sample-full", "LOT-SAMPLE-FULL"),
        headers=admin_headers,
    ).json()
    selected = inbound["packages"][0]
    other = inbound["packages"][1]

    response = client.post(
        f"/api/inbounds/{inbound['id']}/sample",
        json={
            "request_id": "sample-full",
            "package_id": selected["id"],
            "remark": "首桶取样",
        },
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    packages = {item["id"]: item for item in body["packages"]}
    assert packages[selected["id"]]["current_weight"] == "164.940"
    assert packages[selected["id"]]["opened"] is True
    assert packages[other["id"]]["current_weight"] == "165.000"
    assert packages[other["id"]]["opened"] is False
    assert all(item["status"] == "AVAILABLE" for item in body["packages"])
    assert body["lot_status"] == "ACTIVE"
    assert body["status"] == "COMPLETED"
    assert body["current_weight"] == "329.940"
    assert body["sample"]["sample_weight"] == "0.060"


def test_custom_sample_weight_and_sampled_records_list(
    client, admin_headers, material_factory
):
    material = material_factory(code="CUSTOM-SAMPLE")
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "custom-sample-in",
            "LOT-CUSTOM-SAMPLE",
            package_weight="10.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    package = inbound_body["packages"][0]
    response = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "custom-sample",
            "package_id": package["id"],
            "sample_weight": "0.500",
            "remark": "自定义取样量",
        },
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["sample"]["sample_weight"] == "0.500"
    packages = {item["id"]: item for item in body["packages"]}
    assert packages[package["id"]]["current_weight"] == "9.500"
    assert packages[package["id"]]["opened"] is True
    summary = client.get(
        "/api/stocks/summary",
        params={"material_id": material["id"]},
        headers=admin_headers,
    ).json()[0]
    assert summary["available_weight"] == "9.500"

    records = client.get("/api/inbounds/samples", headers=admin_headers)
    assert records.status_code == 200, records.text
    row = next(
        item for item in records.json() if item["id"] == body["sample"]["id"]
    )
    assert row["sample_weight"] == "0.500"
    assert row["lot_number"] == "LOT-CUSTOM-SAMPLE"
    assert row["material"]["code"] == "CUSTOM-SAMPLE"
    assert row["inbound_order_id"] == inbound_body["id"]
    assert row["inbound_order_no"] == inbound_body["order_no"]
    assert row["package_no"] == 1
    assert row["operator_name"]
    assert row["remark"] == "自定义取样量"
    assert row["pending_reentry"] is False



def test_bulk_sample_and_request_id_retry_do_not_double_deduct(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="BULK-8", material_type="BULK")
    payload = make_inbound_payload(
        material["id"],
        "in-bulk-8",
        "LOT-BULK-8",
        actual_weight="8.000",
        package_weight=None,
        package_count=None,
    )
    inbound = client.post("/api/inbounds", json=payload, headers=admin_headers)
    assert inbound.status_code == 201, inbound.text
    body = inbound.json()
    assert body["total_weight"] == "8.000"
    assert body["package_weight"] == "8.000"
    assert body["package_count"] == 1

    sample_payload = {
        "request_id": "sample-bulk-8",
        "package_id": body["packages"][0]["id"],
    }
    sampled = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json=sample_payload,
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    assert sampled.json()["packages"][0]["current_weight"] == "7.940"
    assert sampled.json()["packages"][0]["initial_weight"] == "8.000"

    retry = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json=sample_payload,
        headers=admin_headers,
    )
    assert retry.status_code == 200
    assert retry.json()["sample"]["id"] == sampled.json()["sample"]["id"]
    assert retry.json()["packages"][0]["current_weight"] == "7.940"

    repeated = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json={"request_id": "sample-new-request", "package_id": body["packages"][0]["id"]},
        headers=admin_headers,
    )
    assert repeated.status_code == 409
    assert "重复取样" in repeated.json()["detail"]
    assert db_session.scalar(select(func.count(SampleRecord.id))) == 1
    assert db_session.scalar(
        select(func.count(InventoryTransaction.id)).where(
            InventoryTransaction.transaction_type == TransactionType.SAMPLE
        )
    ) == 1
    final = client.get(f"/api/inbounds/{body['id']}", headers=admin_headers).json()
    assert final["packages"][0]["current_weight"] == "7.940"


def test_expiry_date_is_still_valid_on_the_day(
    client, admin_headers, material_factory
):
    material = material_factory(code="EXP-TODAY", material_type="BULK")
    payload = make_inbound_payload(
        material["id"],
        "in-exp-today",
        "LOT-EXP-TODAY",
        actual_weight="8.000",
        package_weight=None,
        package_count=None,
        expiry_date=str(date.today()),
    )
    inbound = client.post("/api/inbounds", json=payload, headers=admin_headers).json()
    sampled = client.post(
        f"/api/inbounds/{inbound['id']}/sample",
        json={
            "request_id": "sample-exp-today",
            "package_id": inbound["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text


def test_expired_and_insufficient_samples_roll_back(
    client, admin_headers, material_factory
):
    expired_material = material_factory(code="EXP-OLD", material_type="BULK")
    expired_payload = make_inbound_payload(
        expired_material["id"],
        "in-exp-old",
        "LOT-EXP-OLD",
        actual_weight="8.000",
        package_weight=None,
        package_count=None,
        expiry_date=str(date.today() - timedelta(days=1)),
    )
    expired = client.post("/api/inbounds", json=expired_payload, headers=admin_headers).json()
    denied_expired = client.post(
        f"/api/inbounds/{expired['id']}/sample",
        json={"request_id": "sample-exp-old", "package_id": expired["packages"][0]["id"]},
        headers=admin_headers,
    )
    assert denied_expired.status_code == 409
    assert "过期" in denied_expired.json()["detail"]
    expired_after = client.get(
        f"/api/inbounds/{expired['id']}", headers=admin_headers
    ).json()
    assert expired_after["status"] == "PENDING_SAMPLE"
    assert expired_after["packages"][0]["current_weight"] == "8.000"

    small_material = material_factory(code="BULK-SMALL", material_type="BULK")
    small_payload = make_inbound_payload(
        small_material["id"],
        "in-small",
        "LOT-SMALL",
        actual_weight="0.050",
        package_weight=None,
        package_count=None,
    )
    small = client.post("/api/inbounds", json=small_payload, headers=admin_headers).json()
    denied_small = client.post(
        f"/api/inbounds/{small['id']}/sample",
        json={"request_id": "sample-small", "package_id": small["packages"][0]["id"]},
        headers=admin_headers,
    )
    assert denied_small.status_code == 409
    assert "余量不足" in denied_small.json()["detail"]
    small_after = client.get(f"/api/inbounds/{small['id']}", headers=admin_headers).json()
    assert small_after["packages"][0]["current_weight"] == "0.050"
    assert small_after["packages"][0]["opened"] is False
    assert small_after["status"] == "PENDING_SAMPLE"


def test_sample_weight_defaults_to_config_and_can_be_customized(
    client, admin_headers, material_factory, db_session
):
    material = material_factory(code="BULK-CONFIG", material_type="BULK")
    db_session.add(SystemConfig(key="sample_weight_kg", value="0.020"))
    db_session.commit()

    payload = make_inbound_payload(
        material["id"],
        "in-config",
        "LOT-CONFIG",
        actual_weight="8.000",
        package_weight=None,
        package_count=None,
    )
    inbound = client.post("/api/inbounds", json=payload, headers=admin_headers).json()
    sampled = client.post(
        f"/api/inbounds/{inbound['id']}/sample",
        json={
            "request_id": "sample-config",
            "package_id": inbound["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    assert sampled.json()["sample"]["sample_weight"] == "0.020"
    assert sampled.json()["packages"][0]["current_weight"] == "7.980"

    custom_payload = make_inbound_payload(
        material["id"],
        "in-config-custom",
        "LOT-CONFIG-CUSTOM",
        actual_weight="8.000",
        package_weight=None,
        package_count=None,
    )
    custom_inbound = client.post(
        "/api/inbounds", json=custom_payload, headers=admin_headers
    ).json()
    customized = client.post(
        f"/api/inbounds/{custom_inbound['id']}/sample",
        json={
            "request_id": "sample-config-custom",
            "package_id": custom_inbound["packages"][0]["id"],
            "sample_weight": "1.250",
        },
        headers=admin_headers,
    )
    assert customized.status_code == 200, customized.text
    assert customized.json()["sample"]["sample_weight"] == "1.250"
    assert customized.json()["packages"][0]["current_weight"] == "6.750"


def test_exactly_sample_weight_package_is_rejected(
    client, admin_headers, material_factory
):
    material = material_factory(code="BULK-BOUNDARY", material_type="BULK")
    payload = make_inbound_payload(
        material["id"],
        "in-boundary",
        "LOT-BOUNDARY",
        actual_weight="0.060",
        package_weight=None,
        package_count=None,
    )
    inbound = client.post("/api/inbounds", json=payload, headers=admin_headers).json()
    response = client.post(
        f"/api/inbounds/{inbound['id']}/sample",
        json={
            "request_id": "sample-boundary",
            "package_id": inbound["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert response.status_code == 409
    assert "余量不足" in response.json()["detail"]
    unchanged = client.get(
        f"/api/inbounds/{inbound['id']}", headers=admin_headers
    ).json()
    assert unchanged["packages"][0]["current_weight"] == "0.060"
    assert unchanged["packages"][0]["opened"] is False
    assert unchanged["status"] == "PENDING_SAMPLE"
