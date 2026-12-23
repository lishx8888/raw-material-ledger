import csv
import io
import os
import urllib.parse
import zipfile
from pathlib import Path

from tests.test_inbounds import make_inbound_payload


def test_supplier_export_zip_includes_named_licenses_and_filters(
    client, admin_headers, role_headers
):
    raw = client.post(
        "/api/suppliers",
        json={"name": "导出原料供应商", "supplier_category": "RAW"},
        headers=admin_headers,
    )
    assert raw.status_code == 201, raw.text
    packaging = client.post(
        "/api/suppliers",
        json={"name": "导出包材供应商", "supplier_category": "PACKAGING"},
        headers=admin_headers,
    )
    assert packaging.status_code == 201, packaging.text
    pdf_bytes = b"%PDF-1.4\nexport license\n%%EOF"
    uploaded = client.post(
        f"/api/suppliers/{packaging.json()['id']}/license",
        files={"license": ("license.pdf", pdf_bytes, "application/pdf")},
        headers=admin_headers,
    )
    assert uploaded.status_code == 200, uploaded.text

    exported = client.get(
        "/api/suppliers/export",
        params={"supplier_category": "PACKAGING"},
        headers=admin_headers,
    )
    assert exported.status_code == 200, exported.text
    assert exported.headers["x-export-supplier-count"] == "1"
    assert exported.headers["x-export-license-count"] == "1"
    disposition = exported.headers["content-disposition"]
    decoded_filename = urllib.parse.unquote(
        disposition.split("filename*=UTF-8''", 1)[1]
    )
    assert decoded_filename.startswith("供应商台账_包材供应商_")
    assert decoded_filename.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
        names = set(archive.namelist())
        assert names == {"供应商清单.csv", "营业执照/导出包材供应商.pdf"}
        assert archive.read("营业执照/导出包材供应商.pdf") == pdf_bytes
        rows = list(
            csv.reader(
                io.StringIO(archive.read("供应商清单.csv").decode("utf-8-sig"))
            )
        )
    assert rows[0][:2] == ["供应商类别", "供应商名称"]
    assert len(rows) == 2
    assert rows[1][0] == "包材"
    assert rows[1][1] == "导出包材供应商"
    assert "营业执照/导出包材供应商.pdf" in rows[1][5]

    exported_all = client.get("/api/suppliers/export", headers=admin_headers)
    assert exported_all.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exported_all.content)) as archive:
        all_rows = list(
            csv.reader(
                io.StringIO(archive.read("供应商清单.csv").decode("utf-8-sig"))
            )
        )
    assert {row[1] for row in all_rows[1:]} == {"导出原料供应商", "导出包材供应商"}
    assert client.get(
        "/api/suppliers/export", headers=role_headers["viewer"]
    ).status_code == 403
    # 清理本用例上传的营业执照，避免影响共享上传目录的其他测试。
    assert client.delete(
        f"/api/suppliers/{packaging.json()['id']}", headers=admin_headers
    ).status_code == 200


def test_supplier_category_create_update_and_filter(client, admin_headers):
    default_raw = client.post(
        "/api/suppliers",
        json={"name": "默认原料供应商"},
        headers=admin_headers,
    )
    assert default_raw.status_code == 201, default_raw.text
    assert default_raw.json()["supplier_category"] == "RAW"

    packaging = client.post(
        "/api/suppliers",
        json={"name": "包材供应商", "supplier_category": "PACKAGING"},
        headers=admin_headers,
    )
    assert packaging.status_code == 201, packaging.text
    assert packaging.json()["supplier_category"] == "PACKAGING"

    raw_list = client.get(
        "/api/suppliers",
        params={"supplier_category": "RAW"},
        headers=admin_headers,
    ).json()
    assert [row["name"] for row in raw_list] == ["默认原料供应商"]
    package_list = client.get(
        "/api/suppliers",
        params={"supplier_category": "PACKAGING"},
        headers=admin_headers,
    ).json()
    assert [row["name"] for row in package_list] == ["包材供应商"]

    moved = client.patch(
        f"/api/suppliers/{default_raw.json()['id']}",
        json={"supplier_category": "PACKAGING"},
        headers=admin_headers,
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["supplier_category"] == "PACKAGING"

    invalid = client.post(
        "/api/suppliers",
        json={"name": "非法类别", "supplier_category": "INNER"},
        headers=admin_headers,
    )
    assert invalid.status_code == 422


def test_supplier_crud_filters_permissions_and_manual_supplier_kept(
    client, admin_headers, role_headers, material_factory
):
    created = client.post(
        "/api/suppliers",
        json={
            "name": "  新安江化工  ",
            "address": "  建德市新安江街道 1 号 ",
            "contact": " 0571-12345678 ",
            "remark": " 常规供应商 ",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    supplier = created.json()
    assert supplier["name"] == "新安江化工"
    assert supplier["address"] == "建德市新安江街道 1 号"
    assert supplier["contact"] == "0571-12345678"
    assert supplier["remark"] == "常规供应商"
    assert supplier["license_file_name"] is None
    assert supplier["is_active"] is True

    duplicate = client.post(
        "/api/suppliers",
        json={"name": "新安江化工"},
        headers=admin_headers,
    )
    assert duplicate.status_code == 409
    assert "供应商名称" in duplicate.json()["detail"]

    inactive = client.post(
        "/api/suppliers",
        json={"name": "备用供应商", "is_active": False},
        headers=admin_headers,
    )
    assert inactive.status_code == 201, inactive.text

    listed = client.get("/api/suppliers", headers=admin_headers)
    assert listed.status_code == 200
    assert [row["name"] for row in listed.json()] == ["备用供应商", "新安江化工"]

    filtered = client.get(
        "/api/suppliers",
        params={"keyword": "新安江", "is_active": True},
        headers=admin_headers,
    )
    assert [row["id"] for row in filtered.json()] == [supplier["id"]]

    updated = client.patch(
        f"/api/suppliers/{supplier['id']}",
        json={
            "name": "新安江化工二厂",
            "address": "建德市新安江街道 2 号",
            "contact": "0571-87654321",
            "remark": None,
            "is_active": False,
        },
        headers=admin_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "新安江化工二厂"
    assert updated.json()["address"] == "建德市新安江街道 2 号"
    assert updated.json()["contact"] == "0571-87654321"
    assert updated.json()["remark"] is None
    assert updated.json()["is_active"] is False

    duplicate_update = client.patch(
        f"/api/suppliers/{supplier['id']}",
        json={"name": "备用供应商"},
        headers=admin_headers,
    )
    assert duplicate_update.status_code == 409

    for role in ("warehouse", "sampler", "production", "viewer"):
        denied_create = client.post(
            "/api/suppliers",
            json={"name": f"{role}不可新建"},
            headers=role_headers[role],
        )
        assert denied_create.status_code == 403
        denied_update = client.patch(
            f"/api/suppliers/{supplier['id']}",
            json={"remark": "只读"},
            headers=role_headers[role],
        )
        assert denied_update.status_code == 403
        denied_delete = client.delete(
            f"/api/suppliers/{supplier['id']}", headers=role_headers[role]
        )
        assert denied_delete.status_code == 403

    material = material_factory(code="SUPPLIER-INBOUND")
    manual = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"], "supplier-manual-in", "LOT-SUPPLIER-MANUAL", supplier="手工输入的新供应商"
        ),
        headers=admin_headers,
    )
    assert manual.status_code == 201, manual.text
    assert manual.json()["supplier"] == "手工输入的新供应商"

    selected = client.post(
        "/api/inbounds",
        json=make_inbound_payload(
            material["id"], "supplier-selected-in", "LOT-SUPPLIER-SELECTED", supplier="新安江化工二厂"
        ),
        headers=admin_headers,
    )
    assert selected.status_code == 201, selected.text
    assert selected.json()["supplier"] == "新安江化工二厂"

    changed = client.patch(
        f"/api/inbounds/{manual.json()['id']}",
        json={
            "request_id": "supplier-edit-later",
            "reason": "后期修改供应商",
            "supplier": "后期更正供应商",
        },
        headers=admin_headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["supplier"] == "后期更正供应商"

    removed = client.delete(
        f"/api/suppliers/{supplier['id']}", headers=admin_headers
    )
    assert removed.status_code == 200
    assert "历史" in removed.json()["message"]
    assert client.patch(
        f"/api/suppliers/{supplier['id']}",
        json={"remark": "deleted"},
        headers=admin_headers,
    ).status_code == 404


def test_supplier_license_upload_view_replace_remove_and_delete(
    client, admin_headers, role_headers
):
    created = client.post(
        "/api/suppliers",
        json={
            "name": "执照供应商",
            "address": "测试地址",
            "contact": "13800000000",
        },
        headers=admin_headers,
    )
    assert created.status_code == 201, created.text
    supplier_id = created.json()["id"]
    upload_dir = Path(os.environ["UPLOAD_DIR"]) / "suppliers"

    pdf_bytes = b"%PDF-1.4\nlicense test\n%%EOF"
    uploaded = client.post(
        f"/api/suppliers/{supplier_id}/license",
        files={"license": ("营业执照.pdf", pdf_bytes, "application/pdf")},
        headers=admin_headers,
    )
    assert uploaded.status_code == 200, uploaded.text
    body = uploaded.json()
    assert body["license_file_name"] == "营业执照.pdf"
    assert body["license_content_type"] == "application/pdf"
    assert body["license_size"] == len(pdf_bytes)
    assert len(list(upload_dir.iterdir())) == 1

    viewed = client.get(
        f"/api/suppliers/{supplier_id}/license", headers=role_headers["viewer"]
    )
    assert viewed.status_code == 200
    assert viewed.content == pdf_bytes
    assert viewed.headers["content-type"].startswith("application/pdf")

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"0" * 16
    replaced = client.post(
        f"/api/suppliers/{supplier_id}/license",
        files={"license": ("license.png", png_bytes, "image/png")},
        headers=admin_headers,
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["license_file_name"] == "license.png"
    assert replaced.json()["license_content_type"] == "image/png"
    assert len(list(upload_dir.iterdir())) == 1

    bad_extension = client.post(
        f"/api/suppliers/{supplier_id}/license",
        files={"license": ("license.txt", b"plain text", "text/plain")},
        headers=admin_headers,
    )
    assert bad_extension.status_code == 400
    bad_content = client.post(
        f"/api/suppliers/{supplier_id}/license",
        files={"license": ("fake.pdf", b"not a real pdf", "application/pdf")},
        headers=admin_headers,
    )
    assert bad_content.status_code == 400

    for role in ("warehouse", "sampler", "production", "viewer"):
        denied_upload = client.post(
            f"/api/suppliers/{supplier_id}/license",
            files={"license": ("license.png", png_bytes, "image/png")},
            headers=role_headers[role],
        )
        assert denied_upload.status_code == 403
        denied_remove = client.delete(
            f"/api/suppliers/{supplier_id}/license", headers=role_headers[role]
        )
        assert denied_remove.status_code == 403

    removed = client.delete(
        f"/api/suppliers/{supplier_id}/license", headers=admin_headers
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["license_file_name"] is None
    assert removed.json()["license_size"] is None
    assert len(list(upload_dir.iterdir())) == 0
    assert client.get(
        f"/api/suppliers/{supplier_id}/license", headers=admin_headers
    ).status_code == 404

    again = client.post(
        f"/api/suppliers/{supplier_id}/license",
        files={"license": ("license.png", png_bytes, "image/png")},
        headers=admin_headers,
    )
    assert again.status_code == 200
    assert len(list(upload_dir.iterdir())) == 1
    deleted = client.delete(f"/api/suppliers/{supplier_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert len(list(upload_dir.iterdir())) == 0
