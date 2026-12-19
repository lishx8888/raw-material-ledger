def test_admin_login_material_crud_and_filters(client, admin_headers, material_factory):
    me = client.get("/api/auth/me", headers=admin_headers)
    assert me.status_code == 200
    assert me.json()["username"] == "admin"
    assert me.json()["role"] == "ADMIN"

    full = material_factory(code="mat-full")
    assert full["code"] == "MAT-FULL"
    assert full["unit"] == "kg"
    bulk = material_factory(code="MAT-BULK", material_type="BULK", is_active=False)

    filtered = client.get(
        "/api/materials",
        params={"keyword": "full", "is_active": True},
        headers=admin_headers,
    )
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()] == [full["id"]]

    inactive = client.get(
        "/api/materials", params={"is_active": False}, headers=admin_headers
    )
    assert [item["id"] for item in inactive.json()] == [bulk["id"]]

    updated = client.patch(
        f"/api/materials/{full['id']}",
        json={"name": "更新后的原料", "default_package_weight": "120.500"},
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "更新后的原料"
    assert updated.json()["default_package_weight"] == "120.500"

    duplicate = client.post(
        "/api/materials",
        json={
            "code": full["code"],
            "name": "重复编码",
        },
        headers=admin_headers,
    )
    assert duplicate.status_code == 409
    assert "编码" in duplicate.json()["detail"]


def test_same_name_materials_allowed_and_keyword_matches_lot_fields(
    client, admin_headers, material_factory
):
    from tests.test_inbounds import make_inbound_payload

    material = material_factory(code="NAME-SHARED-A", name="共享原料名称")

    same_name = client.post(
        "/api/materials",
        json={
            "code": "NAME-SHARED-B",
            "name": f"  {material['name']}  ",
        },
        headers=admin_headers,
    )
    assert same_name.status_code == 201, same_name.text
    assert same_name.json()["name"] == material["name"]

    other = material_factory(code="NAME-SHARED-C", name="另一原料名称")
    renamed = client.patch(
        f"/api/materials/{other['id']}",
        json={"name": material["name"]},
        headers=admin_headers,
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == material["name"]

    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "name-unique-lot",
            "LOT-KEY-9988",
            supplier="特殊批次供应商",
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text

    for keyword in ("LOT-KEY-9988", "特殊批次供应商"):
        found = client.get(
            "/api/materials", params={"keyword": keyword}, headers=admin_headers
        )
        assert found.status_code == 200
        assert [item["id"] for item in found.json()] == [material["id"]]


def test_admin_delete_unused_material_and_reject_referenced_material(
    client, admin_headers, role_headers, material_factory
):
    from tests.test_inbounds import make_inbound_payload

    unused = material_factory(code="DEL-MAT-UNUSED")
    denied = client.delete(
        f"/api/materials/{unused['id']}", headers=role_headers["warehouse"]
    )
    assert denied.status_code == 403
    deleted = client.delete(
        f"/api/materials/{unused['id']}", headers=admin_headers
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["message"] == "原料已删除"
    assert client.delete(
        f"/api/materials/{unused['id']}", headers=admin_headers
    ).status_code == 404
    recreated = client.post(
        "/api/materials",
        json={"code": "DEL-MAT-UNUSED", "name": "重建原料"},
        headers=admin_headers,
    )
    assert recreated.status_code == 201, recreated.text

    used = material_factory(code="DEL-MAT-USED")
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(used["id"], "del-mat-in", "LOT-DEL-MAT"),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    refused = client.delete(
        f"/api/materials/{used['id']}", headers=admin_headers
    )
    assert refused.status_code == 409
    assert "不能删除" in refused.json()["detail"]
    remaining = client.get(
        "/api/materials", params={"keyword": "DEL-MAT-USED"}, headers=admin_headers
    ).json()
    assert [item["id"] for item in remaining] == [used["id"]]



def test_delete_material_cleans_orphaned_inbound_remnants(
    client, admin_headers, material_factory, db_session
):
    from sqlalchemy import func, select

    from app.models import (
        InventoryLot,
        InventoryPackage,
        Material,
        ReplayRun,
        SampleRecord,
    )
    from tests.test_inbounds import make_inbound_payload

    material = material_factory(code="DEL-MAT-ORPHAN")
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"], "del-orphan-in", "LOT-DEL-ORPHAN"
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "del-orphan-sample",
            "package_id": inbound_body["packages"][0]["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    removed_inbound = client.delete(
        f"/api/inbounds/{inbound_body['id']}", headers=admin_headers
    )
    assert removed_inbound.status_code == 200, removed_inbound.text
    assert db_session.scalar(
        select(func.count(InventoryLot.id)).where(
            InventoryLot.material_id == material["id"]
        )
    ) == 1
    assert db_session.scalar(
        select(func.count(SampleRecord.id))
        .join(InventoryLot, SampleRecord.lot_id == InventoryLot.id)
        .where(InventoryLot.material_id == material["id"])
    ) == 1
    assert db_session.scalar(
        select(func.count(ReplayRun.id)).where(
            ReplayRun.material_id == material["id"]
        )
    ) > 0

    deleted = client.delete(
        f"/api/materials/{material['id']}", headers=admin_headers
    )
    assert deleted.status_code == 200, deleted.text
    db_session.expire_all()
    assert db_session.get(Material, material["id"]) is None
    assert db_session.scalar(
        select(func.count(InventoryLot.id)).where(
            InventoryLot.material_id == material["id"]
        )
    ) == 0
    assert db_session.scalar(
        select(func.count(InventoryPackage.id))
        .join(InventoryLot, InventoryPackage.lot_id == InventoryLot.id)
        .where(InventoryLot.material_id == material["id"])
    ) == 0
    assert db_session.scalar(
        select(func.count(SampleRecord.id))
        .join(InventoryLot, SampleRecord.lot_id == InventoryLot.id)
        .where(InventoryLot.material_id == material["id"])
    ) == 0
    assert db_session.scalar(
        select(func.count(ReplayRun.id)).where(
            ReplayRun.material_id == material["id"]
        )
    ) == 0



def test_material_read_permissions_and_admin_only_writes(
    client, admin_headers, role_headers, material_factory
):
    material = material_factory()
    for headers in role_headers.values():
        response = client.get("/api/materials", headers=headers)
        assert response.status_code == 200
        denied = client.post(
            "/api/materials",
            json={"code": "DENIED", "name": "无权限"},
            headers=headers,
        )
        assert denied.status_code == 403
        denied_patch = client.patch(
            f"/api/materials/{material['id']}",
            json={"is_active": False},
            headers=headers,
        )
        assert denied_patch.status_code == 403

    unauthenticated = client.get("/api/materials")
    assert unauthenticated.status_code == 401
