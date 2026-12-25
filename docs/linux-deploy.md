# 非 Docker（裸机）Linux 部署指南

适用于无法顺畅拉取 Docker 镜像、或偏好直接跑在宿主机上的 Debian/Ubuntu 服务器。
Docker Compose 部署见根目录 `compose.yaml` 与 `readme.md`，本文档与之完全等价，二选一即可。

## 0. 架构与目录规划

```
浏览器 ──▶ nginx :80
            ├── /            → 静态文件（前端构建产物 dist）
            └── /api/        → 反向代理 127.0.0.1:8000（uvicorn / FastAPI 后端）
后端 ──▶ PostgreSQL :5432（本机）
```

| 路径                                         | 用途                       |
| -------------------------------------------- | -------------------------- |
| `/opt/raw-material-ledger`                 | 代码根目录（git clone）    |
| `/opt/raw-material-ledger/backend/.env`    | 后端配置                   |
| `/opt/raw-material-ledger/backend/uploads` | 运行时上传文件，自动创建   |
| `/opt/raw-material-ledger/frontend/dist`   | 前端构建产物，nginx 根目录 |
| `/var/backups/raw-material-ledger`         | 数据库备份（本文档方案）   |

## 1. 安装系统依赖

Debian 12 / Ubuntu 22.04+ 均可。PostgreSQL 15+、Python 3.11+ 都满足要求（Docker 镜像用的是 PG16 + Python 3.12，版本不敏感）。

```bash
apt update
apt install -y python3 python3-venv python3-pip postgresql nginx git curl
```

只在**服务器上构建前端**时才需要 Node 22（也可以在别处构建好 `dist` 再上传，跳过 Node）：

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
apt install -y nodejs
# 国内网络可换 npm 源加速
npm config set registry https://registry.npmmirror.com
```

## 2. 初始化 PostgreSQL

```bash
systemctl enable --now postgresql

sudo -u postgres psql <<'SQL'
CREATE USER raw_ledger WITH PASSWORD '换成强密码';
CREATE DATABASE raw_ledger OWNER raw_ledger;
SQL
```

> 密码避免 `@ : / #` 等 URL 特殊字符，否则写进 `DATABASE_URL` 会解析失败。
> 建议用 `openssl rand -hex 16` 生成。

## 3. 获取代码

```bash
mkdir -p /opt/raw-material-ledger
cd /opt/raw-material-ledger
git clone https://github.com/lishx8888/raw-material-ledger.git .
```

## 4. 部署后端

### 4.1 配置

```bash
cd /opt/raw-material-ledger/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cat > .env <<'EOF'
APP_NAME=原料台账系统
APP_ENV=production
APP_TIMEZONE=Asia/Shanghai
DATABASE_URL=postgresql+psycopg://raw_ledger:换成强密码@localhost:5432/raw_ledger
JWT_SECRET_KEY=换成至少32位的随机串
JWT_ALGORITHM=HS256
JWT_ACCESS_TOKEN_EXPIRE_MINUTES=480
ADMIN_USERNAME=admin
ADMIN_PASSWORD=换成强密码
ADMIN_FULL_NAME=管理员
EOF
chmod 600 .env
```

生成随机值：

```bash
openssl rand -hex 32   # JWT_SECRET_KEY（必须 ≥32 字符）
openssl rand -base64 18 # ADMIN_PASSWORD（必须 ≥8 字符）
```

> `ADMIN_*` 只在**首次**引导时创建管理员，之后改配置不会重置已有账号。

### 4.2 迁移数据库并创建管理员

```bash
cd /opt/raw-material-ledger/backend
.venv/bin/alembic upgrade head
.venv/bin/python -m app.bootstrap
```

### 4.3 systemd 服务

```bash
cat > /etc/systemd/system/raw-material-backend.service <<'EOF'
[Unit]
Description=Raw Material Ledger Backend (FastAPI/uvicorn)
After=network.target postgresql.service
Requires=postgresql.service

[Service]
Type=simple
WorkingDirectory=/opt/raw-material-ledger/backend
ExecStart=/opt/raw-material-ledger/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3
# 专用运行用户（可选，增强隔离；见 4.4 权限说明）
User=www-data
Group=www-data

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now raw-material-backend
```

### 4.4 权限（若使用 User=www-data）

```bash
cd /opt/raw-material-ledger
chown -R www-data:www-data backend/uploads backend/.env
```

> 不想换用户就删掉 unit 里的 `User/Group` 两行，以 root 运行（权限上不推荐）。

## 5. 构建前端并配置 nginx

### 5.1 构建

```bash
cd /opt/raw-material-ledger/frontend
npm ci
npm run build    # 产物在 dist/
```

### 5.2 nginx 站点

```bash
cat > /etc/nginx/sites-available/raw-material-ledger.conf <<'EOF'
server {
    listen 80 default_server;
    listen [::]:80 default_server;
    server_name _;
    server_tokens off;

    root /opt/raw-material-ledger/frontend/dist;
    index index.html;
    charset utf-8;

    client_max_body_size 100m;
    client_body_timeout 60s;

    gzip on;
    gzip_types text/plain text/css application/json application/javascript application/xml image/svg+xml;

    location = /index.html {
        add_header Cache-Control "no-store" always;
    }

    location /assets/ {
        try_files $uri =404;
        access_log off;
        add_header Cache-Control "public, max-age=31536000, immutable" always;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;

        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Connection "";

        proxy_connect_timeout 10s;
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
EOF

ln -sf /etc/nginx/sites-available/raw-material-ledger.conf /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
```

## 6. 验证

```bash
systemctl status raw-material-backend
curl http://127.0.0.1:8000/api/health     # 后端健康检查
curl -I http://127.0.0.1/                 # nginx 静态页
```

浏览器访问 `http://服务器IP/`（80 端口），用 `.env` 里的 `ADMIN_USERNAME` / `ADMIN_PASSWORD` 登录。
防火墙只需放行 80（数据库 5432 和后端 8000 都只监听本机，不对公网暴露）。

## 7. 日常运维

### 更新版本

```bash
cd /opt/raw-material-ledger
git pull

# 后端
cd backend
.venv/bin/pip install -r requirements.txt
.venv/bin/alembic upgrade head
systemctl restart raw-material-backend

# 前端
cd ../frontend
npm ci && npm run build    # nginx 静态目录即时生效，无需重启
```

### 日志与排障

```bash
journalctl -u raw-material-backend -f          # 后端日志
tail -f /var/log/nginx/error.log               # nginx 错误
```

### 数据库备份（cron 每日 2 点，保留 30 天）

```bash
cat > /etc/cron.d/raw-material-ledger-backup <<'EOF'
0 2 * * * postgres pg_dump -d raw_ledger -Fc -f /var/backups/raw-material-ledger/raw_ledger_$(date +\%Y\%m\%d).dump
0 3 * * * root find /var/backups/raw-material-ledger -name "*.dump" -mtime +30 -delete
EOF

mkdir -p /var/backups/raw-material-ledger
chown postgres:postgres /var/backups/raw-material-ledger

# 手动恢复示例
# pg_restore -d raw_ledger --clean /var/backups/raw-material-ledger/raw_ledger_20260101.dump
```

## 8. 与 Docker 部署的差异说明

| 项         | Docker Compose                           | 裸机（本文档）                                    |
| ---------- | ---------------------------------------- | ------------------------------------------------- |
| 入口端口   | `APP_PORT`（默认 8080）                | 80（nginx）                                       |
| 后端监听   | 容器内 0.0.0.0:8000                      | 本机 127.0.0.1:8000                               |
| 数据落盘   | `/opt/raw-material-ledger/postgres`    | PostgreSQL 数据目录（`/var/lib/postgresql/…`） |
| 管理员创建 | 容器首启自动执行                         | 手动执行 `python -m app.bootstrap`              |
| 备份       | 容器内置脚本 + `BACKUP_RETENTION_DAYS` | cron + `pg_dump`（见第 7 节）                   |

两套方案共享同一套环境变量与数据库迁移，随时可以互相迁移（pg_dump / pg_restore 平移数据即可）。
