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
            "material_type": "BULK",
        },
        headers=admin_headers,
    )
    assert duplicate.status_code == 409
    assert "编码" in duplicate.json()["detail"]


def test_material_read_permissions_and_admin_only_writes(
    client, admin_headers, role_headers, material_factory
):
    material = material_factory()
    for headers in role_headers.values():
        response = client.get("/api/materials", headers=headers)
        assert response.status_code == 200
        denied = client.post(
            "/api/materials",
            json={"code": "DENIED", "name": "无权限", "material_type": "BULK"},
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
