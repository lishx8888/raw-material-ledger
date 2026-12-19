#!/bin/sh
set -eu

python - <<'PY'
import os

from sqlalchemy.engine import make_url

required = (
    "DATABASE_URL",
    "JWT_SECRET_KEY",
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD",
    "ADMIN_FULL_NAME",
)
for name in required:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"缺少必需环境变量: {name}")
    if "CHANGE_ME" in value:
        raise SystemExit(f"请替换环境变量中的占位值: {name}")

if len(os.environ["JWT_SECRET_KEY"]) < 32:
    raise SystemExit("JWT_SECRET_KEY 至少需要 32 个字符")
if len(os.environ["ADMIN_PASSWORD"]) < 8:
    raise SystemExit("ADMIN_PASSWORD 至少需要 8 个字符")
if make_url(os.environ["DATABASE_URL"]).host != "db":
    raise SystemExit("生产容器 DATABASE_URL 必须指向 db 服务")
PY

printf '%s\n' "执行数据库迁移..."
alembic upgrade head

printf '%s\n' "执行管理员引导..."
python -m app.bootstrap

printf '%s\n' "启动后端服务..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
