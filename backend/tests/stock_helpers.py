from datetime import date, timedelta


def initial_stock_payload(
    material_id: int,
    request_id: str,
    lot_number: str,
    packages: list[dict],
    package_weight: str = "25.000",
    expiry_days: int = 30,
    **overrides,
):
    payload = {
        "request_id": request_id,
        "material_id": material_id,
        "lot_number": lot_number,
        "package_weight": package_weight,
        "supplier": "期初供应商",
        "supplier_batch_number": f"SUP-{lot_number}",
        "production_date": str(date.today() - timedelta(days=30)),
        "expiry_date": str(date.today() + timedelta(days=expiry_days)),
        "remark": "上线盘点",
        "packages": packages,
    }
    payload.update(overrides)
    return payload
