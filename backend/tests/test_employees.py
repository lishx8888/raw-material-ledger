from datetime import date, timedelta

from tests.issue_helpers import issue_payload
from tests.test_inbounds import make_inbound_payload


def _employee(
    client,
    headers,
    name,
    hire_offset=-30,
    leave_offset=None,
    employee_no=None,
    position=None,
    operations=None,
):
    hire_date = date.today() + timedelta(days=hire_offset)
    payload = {"name": name, "hire_date": hire_date.isoformat()}
    if leave_offset is not None:
        payload["leave_date"] = (date.today() + timedelta(days=leave_offset)).isoformat()
    if employee_no:
        payload["employee_no"] = employee_no
    if position:
        payload["position"] = position
    if operations is not None:
        payload["responsible_operations"] = operations
    response = client.post("/api/employees", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def test_employee_crud_period_validation_and_operation_defaults(
    client, admin_headers, role_headers
):
    active = _employee(
        client,
        admin_headers,
        "张三",
        employee_no="E001",
        position="仓库主管",
        operations=["ISSUE_RAW", "ISSUE_INNER", "ISSUE_OUTER", "INBOUND", "SAMPLE"],
    )
    assert active["employee_no"] == "E001"
    assert active["position"] == "仓库主管"
    assert active["responsible_operations"] == [
        "INBOUND",
        "SAMPLE",
        "ISSUE_RAW",
        "ISSUE_INNER",
        "ISSUE_OUTER",
    ]
    assert active["leave_date"] is None

    duplicate_no = client.post(
        "/api/employees",
        json={
            "name": "重复工号",
            "employee_no": "E001",
            "hire_date": date.today().isoformat(),
        },
        headers=admin_headers,
    )
    assert duplicate_no.status_code == 409

    bad_period = client.post(
        "/api/employees",
        json={
            "name": "日期错误",
            "hire_date": date.today().isoformat(),
            "leave_date": (date.today() - timedelta(days=1)).isoformat(),
        },
        headers=admin_headers,
    )
    assert bad_period.status_code == 422

    bad_operation = client.post(
        "/api/employees",
        json={
            "name": "操作类型错误",
            "hire_date": date.today().isoformat(),
            "responsible_operations": ["UNKNOWN"],
        },
        headers=admin_headers,
    )
    assert bad_operation.status_code == 422

    for role in ("warehouse", "sampler", "production", "viewer"):
        assert client.post(
            "/api/employees",
            json={"name": f"{role}不可建", "hire_date": date.today().isoformat()},
            headers=role_headers[role],
        ).status_code == 403
    assert client.get("/api/employees", headers=role_headers["viewer"]).status_code == 200

    left = _employee(
        client,
        admin_headers,
        "李四",
        hire_offset=-100,
        leave_offset=-1,
        employee_no="E002",
        position="退料员",
        operations=["RETURN"],
    )
    future = _employee(
        client,
        admin_headers,
        "王五",
        hire_offset=5,
        employee_no="E003",
        operations=["EXPIRE"],
    )

    listed = client.get(
        "/api/employees", params={"keyword": "E00"}, headers=admin_headers
    )
    assert listed.status_code == 200
    assert {row["id"] for row in listed.json()} >= {active["id"], left["id"], future["id"]}
    assert next(row for row in listed.json() if row["id"] == left["id"])["position"] == "退料员"

    updated = client.patch(
        f"/api/employees/{left['id']}",
        json={
            "remark": "已办理离职",
            "leave_date": (date.today() - timedelta(days=2)).isoformat(),
            "responsible_operations": ["RETURN", "EXPIRE"],
        },
        headers=admin_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["remark"] == "已办理离职"
    assert updated.json()["responsible_operations"] == ["RETURN", "EXPIRE"]

    updated_active = client.patch(
        f"/api/employees/{active['id']}",
        json={"responsible_operations": ["INBOUND", "SAMPLE", "ISSUE_RAW", "ISSUE_INNER", "ISSUE_OUTER"]},
        headers=admin_headers,
    )
    assert updated_active.status_code == 200, updated_active.text
    assert updated_active.json()["responsible_operations"] == [
        "INBOUND",
        "SAMPLE",
        "ISSUE_RAW",
        "ISSUE_INNER",
        "ISSUE_OUTER",
    ]

    invalid_operations = client.patch(
        f"/api/employees/{active['id']}",
        json={"responsible_operations": ["INBOUND", "BAD"]},
        headers=admin_headers,
    )
    assert invalid_operations.status_code == 422

    invalid_update = client.patch(
        f"/api/employees/{active['id']}",
        json={"leave_date": (date.today() - timedelta(days=99)).isoformat()},
        headers=admin_headers,
    )
    assert invalid_update.status_code == 400

    defaults = client.get("/api/operation-defaults", headers=admin_headers)
    assert defaults.status_code == 200
    assert {row["operation_type"] for row in defaults.json()} == {
        "INBOUND",
        "SAMPLE",
        "ISSUE_RAW",
        "ISSUE_INNER",
        "ISSUE_OUTER",
        "RETURN",
        "EXPIRE",
        "INITIAL_STOCK",
    }
    assert all(row["employee_id"] is None for row in defaults.json())

    denied_defaults = client.put(
        "/api/operation-defaults",
        json={"defaults": [{"operation_type": "INBOUND", "employee_id": active["id"]}]},
        headers=role_headers["warehouse"],
    )
    assert denied_defaults.status_code == 403

    # 不负责该操作的员工、无效操作类型或不存在员工不能设为默认操作人。
    for invalid_employee, operation_type in (
        (left["id"], "INBOUND"),
        (future["id"], "INBOUND"),
        (999999, "INBOUND"),
    ):
        rejected = client.put(
            "/api/operation-defaults",
            json={
                "defaults": [
                    {"operation_type": operation_type, "employee_id": invalid_employee}
                ]
            },
            headers=admin_headers,
        )
        assert rejected.status_code in (400, 404)

    bad_type = client.put(
        "/api/operation-defaults",
        json={"defaults": [{"operation_type": "BAD", "employee_id": active["id"]}]},
        headers=admin_headers,
    )
    assert bad_type.status_code == 400

    saved = client.put(
        "/api/operation-defaults",
        json={
            "defaults": [
                {"operation_type": "INBOUND", "employee_id": active["id"]},
                {"operation_type": "SAMPLE", "employee_id": active["id"]},
                {"operation_type": "RETURN", "employee_id": left["id"]},
                {"operation_type": "ISSUE_RAW", "employee_id": None},
                {"operation_type": "ISSUE_INNER", "employee_id": None},
                {"operation_type": "ISSUE_OUTER", "employee_id": None},
            ]
        },
        headers=admin_headers,
    )
    assert saved.status_code == 200, saved.text
    by_type = {row["operation_type"]: row for row in saved.json()}
    assert by_type["INBOUND"]["employee_id"] == active["id"]
    assert by_type["INBOUND"]["employee_name"] == "张三"
    assert by_type["SAMPLE"]["employee_id"] == active["id"]
    assert by_type["RETURN"]["employee_id"] == left["id"]
    assert by_type["ISSUE_RAW"]["employee_id"] is None
    assert by_type["ISSUE_INNER"]["employee_id"] is None
    assert by_type["ISSUE_OUTER"]["employee_id"] is None

    unreferenced = _employee(
        client,
        admin_headers,
        "临时员工",
        employee_no="E009",
        operations=["INITIAL_STOCK"],
    )
    deleted = client.delete(f"/api/employees/{unreferenced['id']}", headers=admin_headers)
    assert deleted.status_code == 200
    assert client.get(
        "/api/employees", params={"keyword": "E009"}, headers=admin_headers
    ).json() == []


def test_issue_operation_defaults_split_for_raw_inner_outer(
    client, admin_headers, material_factory
):
    raw = _employee(
        client,
        admin_headers,
        "原料领料员",
        employee_no="IR-1",
        operations=["ISSUE_RAW"],
    )
    inner = _employee(
        client,
        admin_headers,
        "内包领料员",
        employee_no="II-1",
        operations=["ISSUE_INNER"],
    )
    outer = _employee(
        client,
        admin_headers,
        "外包领料员",
        employee_no="IO-1",
        operations=["ISSUE_OUTER"],
    )

    expected = {
        "ISSUE_RAW": raw["id"],
        "ISSUE_INNER": inner["id"],
        "ISSUE_OUTER": outer["id"],
    }
    for operation_type, employee_id in expected.items():
        response = client.get(
            "/api/operation-defaults/effective",
            params={"operation_type": operation_type},
            headers=admin_headers,
        )
        assert response.status_code == 200, response.text
        row = response.json()[0]
        assert row["employee_id"] == employee_id
        assert row["source"] == "RESPONSIBLE"

    # 旧通用领用类型不再允许用于员工负责操作。
    legacy = client.post(
        "/api/employees",
        json={
            "name": "旧领用类型",
            "hire_date": date.today().isoformat(),
            "responsible_operations": ["ISSUE"],
        },
        headers=admin_headers,
    )
    assert legacy.status_code == 422

    # 默认人员设置必须分别匹配对应负责操作。
    rejected = client.put(
        "/api/operation-defaults",
        json={
            "defaults": [
                {"operation_type": "ISSUE_OUTER", "employee_id": inner["id"]}
            ]
        },
        headers=admin_headers,
    )
    assert rejected.status_code == 400


def test_effective_defaults_follow_business_date_responsibility_and_admin_fallback(
    client, admin_headers, role_headers
):
    zhang = _employee(
        client,
        admin_headers,
        "入库张",
        hire_offset=-100,
        leave_offset=-10,
        employee_no="IN-1",
        operations=["INBOUND", "EXPIRE"],
    )
    li = _employee(
        client,
        admin_headers,
        "入库李",
        hire_offset=-5,
        employee_no="IN-2",
        operations=["INBOUND", "ISSUE_RAW"],
    )

    def effective(operation_type, offset, headers=admin_headers):
        response = client.get(
            "/api/operation-defaults/effective",
            params={"operation_type": operation_type, "on_date": _day(offset)},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        rows = response.json()
        assert len(rows) == 1
        return rows[0]

    # 负责人当前已离职且无替换人员：当前日期回退管理员。
    expire_today = effective("EXPIRE", 0)
    assert expire_today["source"] == "ADMIN_FALLBACK"
    assert expire_today["employee_id"] is None
    assert expire_today["employee_name"] == "测试管理员"
    # 历史日期仍在张在职期间，按负责操作解析到张。
    expire_history = effective("EXPIRE", -30)
    assert expire_history["source"] == "RESPONSIBLE"
    assert expire_history["employee_id"] == zhang["id"]
    # 非管理员登录时，管理员兜底仍是管理员姓名，而不是当前录入人。
    expire_clerk = effective("EXPIRE", 0, headers=role_headers["warehouse"])
    assert expire_clerk["source"] == "ADMIN_FALLBACK"
    assert expire_clerk["employee_name"] == "测试管理员"

    # 没有任何员工负责的操作，当前日期直接管理员兜底。
    sample_today = effective("SAMPLE", 0)
    assert sample_today["source"] == "ADMIN_FALLBACK"
    assert sample_today["employee_name"] == "测试管理员"

    # 入库：历史日期按当时在职负责人；交接空档期回退管理员；当前取新负责人。
    assert effective("INBOUND", -50)["employee_id"] == zhang["id"]
    gap = effective("INBOUND", -7)
    assert gap["source"] == "ADMIN_FALLBACK"
    assert gap["employee_name"] == "测试管理员"
    assert effective("INBOUND", -3)["employee_id"] == li["id"]
    assert effective("INBOUND", 0)["employee_id"] == li["id"]

    # 多名在职负责人且未定义默认人员时，取入职最早的负责员工。
    zhao = _employee(
        client,
        admin_headers,
        "入库赵",
        hire_offset=-15,
        employee_no="IN-3",
        operations=["INBOUND"],
    )
    assert effective("INBOUND", 0)["employee_id"] == zhao["id"]

    # 显式默认负责人优先于入职最早规则（李比赵晚入职，但被设为默认）。
    saved_li = client.put(
        "/api/operation-defaults",
        json={
            "defaults": [
                {"operation_type": "INBOUND", "employee_id": li["id"]},
            ]
        },
        headers=admin_headers,
    )
    assert saved_li.status_code == 200, saved_li.text
    assert effective("INBOUND", 0)["employee_id"] == li["id"]

    saved_zhang = client.put(
        "/api/operation-defaults",
        json={
            "defaults": [
                {"operation_type": "INBOUND", "employee_id": zhang["id"]},
            ]
        },
        headers=admin_headers,
    )
    assert saved_zhang.status_code == 200, saved_zhang.text
    # 默认指定离职的张：当前日期忽略，回退到入职最早的在职负责人赵（而不是晚入职的李）。
    assert effective("INBOUND", 0)["employee_id"] == zhao["id"]
    # 张在职的历史日期，默认指定优先于赵。
    assert effective("INBOUND", -20)["employee_id"] == zhang["id"]

    cleared = client.put(
        "/api/operation-defaults",
        json={"defaults": [{"operation_type": "INBOUND", "employee_id": None}]},
        headers=admin_headers,
    )
    assert cleared.status_code == 200, cleared.text
    assert effective("INBOUND", 0)["employee_id"] == zhao["id"]

    all_defaults = client.get("/api/operation-defaults/effective", headers=admin_headers)
    assert all_defaults.status_code == 200
    assert {row["operation_type"] for row in all_defaults.json()} == {
        "INBOUND",
        "SAMPLE",
        "ISSUE_RAW",
        "ISSUE_INNER",
        "ISSUE_OUTER",
        "RETURN",
        "EXPIRE",
        "INITIAL_STOCK",
    }
    invalid_query = client.get(
        "/api/operation-defaults/effective",
        params={"operation_type": "BAD"},
        headers=admin_headers,
    )
    assert invalid_query.status_code == 400


def test_logged_in_linked_employee_has_highest_priority(
    client, admin_headers, role_headers
):
    early = _employee(
        client,
        admin_headers,
        "早入职张",
        hire_offset=-100,
        employee_no="LINK-1",
        operations=["INBOUND", "ISSUE_RAW"],
    )
    late = _employee(
        client,
        admin_headers,
        "晚入职李",
        hire_offset=-20,
        employee_no="LINK-2",
        operations=["INBOUND", "ISSUE_RAW"],
    )

    def effective(headers, offset=0, operation_type="INBOUND"):
        response = client.get(
            "/api/operation-defaults/effective",
            params={"operation_type": operation_type, "on_date": _day(offset)},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        rows = response.json()
        assert len(rows) == 1
        return rows[0]

    # 未关联登录账号时，未设置默认人员取入职最早的负责员工。
    assert effective(admin_headers)["employee_id"] == early["id"]

    created = client.post(
        "/api/users",
        json={
            "username": "li.user",
            "full_name": "李账号",
            "password": "LinkPass123!",
            "role": "WAREHOUSE",
            "is_active": True,
            "employee_id": late["id"],
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    created_body = created.json()
    assert created_body["employee_id"] == late["id"]
    assert created_body["employee_name"] == "晚入职李"

    duplicate = client.post(
        "/api/users",
        json={
            "username": "li.dup",
            "full_name": "重复关联",
            "password": "LinkPass123!",
            "role": "VIEWER",
            "is_active": True,
            "employee_id": late["id"],
        },
        headers=admin_headers,
    )
    assert duplicate.status_code == 409

    missing = client.post(
        "/api/users",
        json={
            "username": "missing.employee",
            "full_name": "不存在员工",
            "password": "LinkPass123!",
            "role": "VIEWER",
            "is_active": True,
            "employee_id": 999999,
        },
        headers=admin_headers,
    )
    assert missing.status_code == 404

    login = client.post(
        "/api/auth/login",
        data={"username": "li.user", "password": "LinkPass123!"},
    )
    assert login.status_code == 200, login.text
    li_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # 登录账号关联李且李负责入库：登录李时最优先取李，与入职先后无关。
    assert effective(li_headers)["employee_id"] == late["id"]

    # 即使管理员设置了默认入库张，登录李仍最优先取李本人。
    saved = client.put(
        "/api/operation-defaults",
        json={
            "defaults": [
                {"operation_type": "INBOUND", "employee_id": early["id"]},
            ]
        },
        headers=admin_headers,
    )
    assert saved.status_code == 200, saved.text
    assert effective(li_headers)["employee_id"] == late["id"]
    # 其他未关联员工的账号仍按默认设置取张。
    assert effective(role_headers["warehouse"])["employee_id"] == early["id"]

    # 历史日期李尚未入职时，登录李不能优先，退回默认设置张。
    assert effective(li_headers, -50)["employee_id"] == early["id"]

    # 登录李但操作类型不是李负责的，不享受登录人优先，且无负责人时管理员兜底。
    expire = effective(li_headers, 0, "EXPIRE")
    assert expire["source"] == "ADMIN_FALLBACK"
    assert expire["employee_id"] is None

    # 解除账号关联后，登录李不再优先。
    users = client.get("/api/users", headers=admin_headers)
    assert users.status_code == 200
    matched = next(row for row in users.json() if row["username"] == "li.user")
    assert matched["employee_id"] == late["id"]
    cleared = client.patch(
        f"/api/users/{created_body['id']}",
        json={"employee_id": None},
        headers=admin_headers,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["employee_id"] is None
    assert cleared.json()["employee_name"] is None
    assert effective(li_headers)["employee_id"] == early["id"]

    # 重新关联到早入职张，更新响应返回关联员工姓名。
    linked = client.patch(
        f"/api/users/{created_body['id']}",
        json={"employee_id": early["id"]},
        headers=admin_headers,
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["employee_id"] == early["id"]
    assert linked.json()["employee_name"] == "早入职张"


def test_edit_operations_operator_follows_business_date_and_responsibility(
    client, admin_headers, material_factory
):
    zhang = _employee(
        client,
        admin_headers,
        "历史入库张",
        hire_offset=-100,
        leave_offset=-10,
        employee_no="HIS-1",
        operations=["INBOUND", "SAMPLE", "ISSUE_RAW", "ISSUE_INNER", "ISSUE_OUTER", "RETURN"],
    )
    li = _employee(
        client,
        admin_headers,
        "新任入库李",
        hire_offset=-5,
        employee_no="HIS-2",
        operations=["INBOUND", "SAMPLE", "ISSUE_RAW", "ISSUE_INNER", "ISSUE_OUTER", "RETURN"],
    )
    material = material_factory(code="EMP-HIS-MAT")
    received = f"{_day(-50)}T09:00:00+08:00"
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "emp-his-inbound",
            "LOT-EMP-HIS",
            received_at=received,
            package_weight="100.000",
            package_count=1,
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    inbound_id = inbound_body["id"]

    # 仅更正实际操作人，不修改其他字段；按入库业务日期校验在职期间。
    rejected_edit = client.patch(
        f"/api/inbounds/{inbound_id}",
        json={
            "request_id": "emp-his-reject",
            "reason": "更正历史入库操作人",
            "operator_employee_id": li["id"],
        },
        headers=admin_headers,
    )
    assert rejected_edit.status_code == 400
    assert "尚未入职" in rejected_edit.json()["detail"]

    edited_inbound = client.patch(
        f"/api/inbounds/{inbound_id}",
        json={
            "request_id": "emp-his-edit-inbound",
            "reason": "更正历史入库操作人",
            "operator_employee_id": zhang["id"],
        },
        headers=admin_headers,
    )
    assert edited_inbound.status_code == 200, edited_inbound.text
    edited_inbound_body = edited_inbound.json()
    assert edited_inbound_body["operator_name"] == "历史入库张"
    assert edited_inbound_body["operator_employee_id"] == zhang["id"]
    assert edited_inbound_body["recorder_name"] == "测试管理员"

    sample_time = f"{_day(-49)}T10:00:00+08:00"
    sampled = client.post(
        f"/api/inbounds/{inbound_id}/sample",
        json={
            "request_id": "emp-his-sample",
            "package_id": inbound_body["packages"][0]["id"],
            "sampled_at": sample_time,
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    sample_id = sampled.json()["sample"]["id"]
    edited_sample = client.patch(
        f"/api/inbounds/samples/{sample_id}",
        json={
            "request_id": "emp-his-edit-sample",
            "reason": "更正历史取样操作人",
            "operator_employee_id": zhang["id"],
        },
        headers=admin_headers,
    )
    assert edited_sample.status_code == 200, edited_sample.text
    edited_sample_body = edited_sample.json()["sample"]
    assert edited_sample_body["operator_name"] == "历史入库张"
    assert edited_sample_body["operator_employee_id"] == zhang["id"]
    assert edited_sample_body["recorder_name"] == "测试管理员"

    issue = client.post(
        "/api/issues",
        json=issue_payload(
            material["id"],
            "emp-his-issue",
            "60.000",
            issued_at=f"{_day(-48)}T10:00:00+08:00",
        ),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()
    edited_issue = client.patch(
        f"/api/issues/{issue_body['id']}",
        json={
            "request_id": "emp-his-edit-issue",
            "reason": "更正历史领用人",
            "operator_employee_id": zhang["id"],
        },
        headers=admin_headers,
    )
    assert edited_issue.status_code == 200, edited_issue.text
    edited_issue_body = edited_issue.json()
    assert edited_issue_body["applicant_name"] == "历史入库张"
    assert edited_issue_body["applicant_employee_id"] == zhang["id"]
    assert edited_issue_body["applicant_id"] is None
    assert edited_issue_body["issuer_name"] == "测试管理员"

    returned = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={
            "request_id": "emp-his-return",
            "returned_at": f"{_day(-47)}T10:00:00+08:00",
        },
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    return_id = returned.json()["return_order"]["id"]
    # 只更正退料人，不提供 returned_at 也允许。
    edited_return = client.patch(
        f"/api/returns/{return_id}",
        json={
            "request_id": "emp-his-edit-return",
            "reason": "更正历史退料人",
            "operator_employee_id": zhang["id"],
        },
        headers=admin_headers,
    )
    assert edited_return.status_code == 200, edited_return.text
    edited_return_body = edited_return.json()["return_order"]
    assert edited_return_body["operator_name"] == "历史入库张"
    assert edited_return_body["operator_employee_id"] == zhang["id"]
    assert edited_return_body["recorder_name"] == "测试管理员"

    ledger = client.get(
        "/api/ledger",
        params={"material_id": material["id"]},
        headers=admin_headers,
    )
    assert ledger.status_code == 200
    by_type = {
        entry["transaction_type"]: entry
        for entry in ledger.json()
        if entry["is_current"]
    }
    for transaction_type in ("INBOUND", "SAMPLE", "ISSUE", "RETURN"):
        assert by_type[transaction_type]["operator_name"] == "历史入库张"
        assert by_type[transaction_type]["operator_employee_id"] == zhang["id"]
        assert by_type[transaction_type]["recorder_name"] == "测试管理员"


def test_actual_operator_and_recorder_recorded_across_operations(
    client, admin_headers, material_factory
):
    e1 = _employee(client, admin_headers, "取样员甲", employee_no="OP-1")
    e2 = _employee(client, admin_headers, "退料员乙", employee_no="OP-2")
    left = _employee(
        client, admin_headers, "已离职丙", hire_offset=-60, leave_offset=-20, employee_no="OP-3"
    )
    future = _employee(client, admin_headers, "未入职丁", hire_offset=6, employee_no="OP-4")
    material = material_factory(code="EMP-OP-MAT")

    received = f"{(date.today() - timedelta(days=3)).isoformat()}T10:00:00+08:00"
    inbound = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "emp-op-inbound",
            "LOT-EMP-OP",
            received_at=received,
            operator_name="  外来装卸甲  ",
        ),
        headers=admin_headers,
    )
    assert inbound.status_code == 201, inbound.text
    inbound_body = inbound.json()
    assert inbound_body["operator_name"] == "外来装卸甲"
    assert inbound_body["operator_employee_id"] is None
    assert inbound_body["recorder_name"] == "测试管理员"

    rejected_left = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "emp-op-left",
            "LOT-EMP-OP-LEFT",
            received_at=received,
            operator_employee_id=left["id"],
        ),
        headers=admin_headers,
    )
    assert rejected_left.status_code == 400
    assert "离职" in rejected_left.json()["detail"]
    rejected_future = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"],
            "emp-op-future",
            "LOT-EMP-OP-FUTURE",
            received_at=received,
            operator_employee_id=future["id"],
        ),
        headers=admin_headers,
    )
    assert rejected_future.status_code == 400
    assert "入职" in rejected_future.json()["detail"]

    sample_time = f"{(date.today() - timedelta(days=2)).isoformat()}T10:00:00+08:00"
    sampled = client.post(
        f"/api/inbounds/{inbound_body['id']}/sample",
        json={
            "request_id": "emp-op-sample",
            "package_id": inbound_body["packages"][0]["id"],
            "sampled_at": sample_time,
            "operator_employee_id": e1["id"],
        },
        headers=admin_headers,
    )
    assert sampled.status_code == 200, sampled.text
    sample = sampled.json()["sample"]
    assert sample["operator_name"] == "取样员甲"
    assert sample["operator_employee_id"] == e1["id"]
    assert sample["recorder_name"] == "测试管理员"

    issue = client.post(
        "/api/issues",
        json=issue_payload(
            material["id"],
            "emp-op-issue",
            "60.000",
            issued_at=f"{(date.today() - timedelta(days=1)).isoformat()}T17:00:00+08:00",
            operator_name="外来领料人",
        ),
        headers=admin_headers,
    )
    assert issue.status_code == 201, issue.text
    issue_body = issue.json()
    assert issue_body["applicant_name"] == "外来领料人"
    assert issue_body["applicant_id"] is None
    assert issue_body["applicant_employee_id"] is None
    assert issue_body["issuer_name"] == "测试管理员"

    returned = client.post(
        f"/api/issues/{issue_body['id']}/return",
        json={
            "request_id": "emp-op-return",
            "returned_at": f"{date.today().isoformat()}T13:00:00+08:00",
            "operator_employee_id": e2["id"],
        },
        headers=admin_headers,
    )
    assert returned.status_code == 200, returned.text
    return_order = returned.json()["return_order"]
    assert return_order["operator_name"] == "退料员乙"
    assert return_order["operator_employee_id"] == e2["id"]
    assert return_order["recorder_name"] == "测试管理员"

    ledger = client.get(
        "/api/ledger",
        params={"material_id": material["id"]},
        headers=admin_headers,
    )
    assert ledger.status_code == 200
    entries = ledger.json()
    by_type = {entry["transaction_type"]: entry for entry in entries if entry["is_current"]}
    assert by_type["INBOUND"]["operator_name"] == "外来装卸甲"
    assert by_type["INBOUND"]["recorder_name"] == "测试管理员"
    assert by_type["SAMPLE"]["operator_name"] == "取样员甲"
    assert by_type["SAMPLE"]["operator_employee_id"] == e1["id"]
    assert by_type["SAMPLE"]["recorder_name"] == "测试管理员"
    assert by_type["ISSUE"]["operator_name"] == "外来领料人"
    assert by_type["ISSUE"]["recorder_name"] == "测试管理员"
    assert by_type["RETURN"]["operator_name"] == "退料员乙"
    assert by_type["RETURN"]["operator_employee_id"] == e2["id"]
    assert by_type["RETURN"]["recorder_name"] == "测试管理员"

    blocked_delete = client.delete(f"/api/employees/{e1['id']}", headers=admin_headers)
    assert blocked_delete.status_code == 409
    assert "业务" in blocked_delete.json()["detail"] or "记录" in blocked_delete.json()["detail"]
