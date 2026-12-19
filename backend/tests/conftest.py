import os

import pytest
from fastapi.testclient import TestClient


os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_PASSWORD"] = "AdminPass123!"
os.environ["ADMIN_FULL_NAME"] = "测试管理员"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-with-at-least-32-characters"
os.environ["APP_TIMEZONE"] = "Asia/Shanghai"

from app.database import SessionLocal, engine
from app.main import app
from app.models import Base, Role, User
from app.security import hash_password


TEST_PASSWORD = "RolePass123!"


@pytest.fixture
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db_session(client):
    with SessionLocal() as db:
        yield db


@pytest.fixture
def role_users(client):
    password_hash = hash_password(TEST_PASSWORD)
    users = {}
    with SessionLocal() as db:
        for role in (
            Role.WAREHOUSE,
            Role.SAMPLER,
            Role.PRODUCTION,
            Role.VIEWER,
        ):
            username = role.value.lower()
            db.add(
                User(
                    username=username,
                    full_name=f"{username}测试员",
                    password_hash=password_hash,
                    role=role,
                    is_active=True,
                )
            )
            users[username] = TEST_PASSWORD
        db.commit()
    return users


@pytest.fixture
def login_as(client):
    def login(username: str, password: str) -> dict[str, str]:
        response = client.post(
            "/api/auth/login",
            data={"username": username, "password": password},
        )
        assert response.status_code == 200, response.text
        token = response.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return login


@pytest.fixture
def admin_headers(login_as):
    return login_as("admin", os.environ["ADMIN_PASSWORD"])


@pytest.fixture
def role_headers(role_users, login_as):
    return {
        username: login_as(username, password)
        for username, password in role_users.items()
    }


@pytest.fixture
def material_factory(client, admin_headers):
    def create(
        code: str = "MAT-001",
        material_type: str = "FULL_PACKAGE",
        **overrides,
    ):
        payload = {
            "code": code,
            "name": f"{code}原料",
            "material_type": material_type,
            "default_package_weight": (
                "165.000" if material_type == "FULL_PACKAGE" else None
            ),
            "specification": "测试规格",
            "supplier": "默认供应商",
            "is_active": True,
        }
        payload.update(overrides)
        response = client.post(
            "/api/materials", json=payload, headers=admin_headers
        )
        assert response.status_code == 201, response.text
        return response.json()

    return create
