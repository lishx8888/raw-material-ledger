from datetime import date, timedelta

from tests.test_inbounds import make_inbound_payload


def _create_user(client, headers, username, role, permissions=None, password="UserPass123!"):
    payload = {
        "username": username,
        "full_name": f"{username}用户",
        "password": password,
        "role": role,
        "is_active": True,
    }
    if permissions is not None:
        payload["permissions"] = permissions
    response = client.post("/api/users", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json(), password


def _login(client, username, password):
    response = client.post(
        "/api/auth/login", data={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_role_templates_custom_permissions_and_enforcement(
    client, admin_headers, material_factory
):
    admin_me = client.get("/api/auth/me", headers=admin_headers)
    assert admin_me.status_code == 200
    admin_permissions = admin_me.json()["permissions"]
    assert {"view", "inbound.create", "user.manage", "config.manage", "master.manage"} <= set(
        admin_permissions
    )

    material = material_factory(code="PERM-MAT", name="权限测试原料")

    receiver, receiver_password = _create_user(
        client, admin_headers, "perm.receiver", "RECEIVER"
    )
    assert receiver["role"] == "RECEIVER"
    assert receiver["permissions"] == ["view", "inbound.create", "inbound.edit"]
    receiver_headers = _login(client, "perm.receiver", receiver_password)
    receiver_me = client.get("/api/auth/me", headers=receiver_headers).json()
    assert receiver_me["permissions"] == receiver["permissions"]
    assert client.get("/api/materials", headers=receiver_headers).status_code == 200

    created_inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "perm-receiver-inbound",
            "PERM-LOT-1",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=receiver_headers,
    )
    assert created_inbound.status_code == 201, created_inbound.text
    assert client.post(
        "/api/materials",
        json={
            "code": "PERM-DENIED",
            "name": "无权物料",
            "supplier": None,
            "unit": "kg",
            "is_active": True,
        },
        headers=receiver_headers,
    ).status_code == 403
    assert client.get("/api/users", headers=receiver_headers).status_code == 403
    assert client.get("/api/ledger/export", headers=receiver_headers).status_code == 403

    # 自定义权限可与角色模板不同。
    custom, custom_password = _create_user(
        client,
        admin_headers,
        "perm.custom",
        "VIEWER",
        permissions=["view", "inbound.create", "ledger.export"],
    )
    assert custom["permissions"] == ["view", "ledger.export", "inbound.create"]
    custom_headers = _login(client, "perm.custom", custom_password)
    assert client.get("/api/ledger/export", headers=custom_headers).status_code == 200
    assert client.get("/api/users", headers=custom_headers).status_code == 403
    assert client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "perm-custom-inbound",
            "PERM-LOT-2",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=custom_headers,
    ).status_code == 201

    # 修改权限后立即生效。
    changed = client.patch(
        f"/api/users/{custom['id']}",
        json={"permissions": ["view", "ledger.export"]},
        headers=admin_headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["permissions"] == ["view", "ledger.export"]
    assert client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "perm-custom-denied",
            "PERM-LOT-3",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=custom_headers,
    ).status_code == 403

    # 只改角色且未传权限时，恢复为新角色模板。
    role_only = client.patch(
        f"/api/users/{custom['id']}",
        json={"role": "AUDITOR"},
        headers=admin_headers,
    )
    assert role_only.status_code == 200, role_only.text
    assert role_only.json()["permissions"] == ["view", "ledger.export"]
    assert client.get("/api/ledger/export", headers=custom_headers).status_code == 200

    invalid_perm = client.post(
        "/api/users",
        json={
            "username": "perm.bad",
            "full_name": "非法权限",
            "password": "UserPass123!",
            "role": "VIEWER",
            "permissions": ["view", "unknown.permission"],
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert invalid_perm.status_code == 422

    invalid_role = client.post(
        "/api/users",
        json={
            "username": "perm.badrole",
            "full_name": "非法角色",
            "password": "UserPass123!",
            "role": "UNKNOWN",
            "is_active": True,
        },
        headers=admin_headers,
    )
    assert invalid_role.status_code == 422

    admin_me_before = client.get("/api/auth/me", headers=admin_headers).json()
    self_remove = client.patch(
        f"/api/users/{admin_me_before['id']}",
        json={"permissions": ["view", "ledger.export"]},
        headers=admin_headers,
    )
    assert self_remove.status_code == 400
    assert "用户管理权限" in self_remove.json()["detail"]

    # 基础资料管理员可以维护物料，但不能管理用户或执行业务操作。
    master, master_password = _create_user(
        client, admin_headers, "perm.master", "MASTER_DATA"
    )
    assert master["permissions"] == ["view", "master.manage"]
    master_headers = _login(client, "perm.master", master_password)
    assert client.post(
        "/api/materials",
        json={
            "code": "PERM-MASTER-OK",
            "name": "基础资料管理物料",
            "supplier": None,
            "unit": "kg",
            "is_active": True,
        },
        headers=master_headers,
    ).status_code == 201
    assert client.get("/api/users", headers=master_headers).status_code == 403
    assert client.get("/api/ledger/export", headers=master_headers).status_code == 403

    # 财务/审计查询员只读并可导出，但不能执行入库。
    auditor, auditor_password = _create_user(
        client, admin_headers, "perm.auditor", "AUDITOR"
    )
    assert auditor["permissions"] == ["view", "ledger.export"]
    auditor_headers = _login(client, "perm.auditor", auditor_password)
    assert client.get("/api/ledger/export", headers=auditor_headers).status_code == 200
    assert client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "perm-auditor-denied",
            "PERM-LOT-4",
            package_weight="10.000",
            package_count=1,
            expiry_date=str(date.today() + timedelta(days=30)),
        ),
        headers=auditor_headers,
    ).status_code == 403
