from datetime import date, timedelta

from tests.test_inbounds import make_inbound_payload


def create_sampled_lot(
    client,
    headers,
    material_id: int,
    request_prefix: str,
    lot_number: str,
    package_weight: str = "165.000",
    package_count: int = 1,
    actual_weight: str | None = None,
    expiry_days: int = 30,
):
    overrides = {
        "package_weight": package_weight,
        "package_count": package_count,
        "expiry_date": str(date.today() + timedelta(days=expiry_days)),
    }
    if actual_weight is not None:
        overrides.update(
            actual_weight=actual_weight,
            package_weight=None,
            package_count=None,
        )
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material_id,
            f"{request_prefix}-inbound",
            lot_number,
            **overrides,
        ),
        headers=headers,
    )
    assert inbound.status_code == 201, inbound.text
    body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{body['id']}/sample",
        json={
            "request_id": f"{request_prefix}-sample",
            "package_id": body["packages"][0]["id"],
        },
        headers=headers,
    )
    assert sampled.status_code == 200, sampled.text
    return sampled.json()


def issue_payload(material_id: int, request_id: str, requested_weight: str, **overrides):
    payload = {
        "request_id": request_id,
        "material_id": material_id,
        "requested_weight": requested_weight,
        "remark": "领用测试",
    }
    payload.update(overrides)
    return payload
