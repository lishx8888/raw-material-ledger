#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd "$SCRIPT_DIR/.." && pwd)
COMPOSE_FILE="$PROJECT_DIR/compose.yaml"
ENV_FILE="$PROJECT_DIR/.env"
BUILD=1

usage() {
    cat <<'EOF'
用法：./scripts/start.sh [选项]

构建镜像并启动原料台账系统（Docker Compose 生产部署）。
选项：
  --no-build    不重新构建镜像，直接使用本机已有镜像启动（离线部署/快速重启）
  -h, --help    显示本帮助
EOF
}

for arg in "$@"; do
    case "$arg" in
        --no-build) BUILD=0 ;;
        -h|--help) usage; exit 0 ;;
        *) printf '错误：不支持的参数 %s。\n' "$arg" >&2; usage >&2; exit 2 ;;
    esac
done

compose() {
    docker compose --project-directory "$PROJECT_DIR" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

wait_for_health() {
    service=$1
    attempts=${HEALTHCHECK_ATTEMPTS:-90}
    case "$attempts" in
        ''|*[!0-9]*|0)
            printf '%s\n' "错误：HEALTHCHECK_ATTEMPTS 必须为正整数。" >&2
            return 1
            ;;
    esac
    while [ "$attempts" -gt 0 ]; do
        container_id=$(compose ps -q "$service" 2>/dev/null || true)
        status=""
        if [ -n "$container_id" ]; then
            status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$container_id" 2>/dev/null || true)
        fi
        if [ "$status" = "healthy" ]; then
            printf '%s 服务健康。\n' "$service"
            return 0
        fi
        attempts=$((attempts - 1))
        sleep 2
    done
    printf '错误：%s 服务未通过健康检查。\n' "$service" >&2
    printf '%s\n' "请检查日志后再重试：" >&2
    printf '  docker compose --project-directory %s --env-file %s -f %s logs --tail=200 %s\n' "$PROJECT_DIR" "$ENV_FILE" "$COMPOSE_FILE" "$service" >&2
    compose ps -a >&2
    return 1
}

if ! command -v docker >/dev/null 2>&1; then
    printf '%s\n' "错误：未找到 docker 命令。" >&2
    exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
    printf '%s\n' "错误：未找到 Docker Compose v2 插件。" >&2
    exit 1
fi
if ! docker info >/dev/null 2>&1; then
    printf '%s\n' "错误：Docker 守护进程不可用或当前用户无权限。" >&2
    exit 1
fi
if [ ! -f "$ENV_FILE" ]; then
    printf '%s\n' "错误：缺少根目录 .env，请先由 .env.example 创建并填写完整。" >&2
    exit 1
fi
if grep -Eq '^[[:space:]]*(POSTGRES_PASSWORD|POSTGRES_USER|JWT_SECRET_KEY|ADMIN_PASSWORD|ADMIN_USERNAME|ADMIN_FULL_NAME)=.*CHANGE_ME' "$ENV_FILE"; then
    printf '%s\n' "错误：根目录 .env 中仍包含 CHANGE_ME 占位值，请先替换为真实配置。" >&2
    exit 1
fi

compose config --quiet

if [ "$BUILD" -eq 1 ]; then
    printf '%s\n' "正在构建并启动服务（后台运行）..."
    compose up -d --build
else
    printf '%s\n' "使用已有镜像启动服务（--no-build）..."
    compose up -d --no-build
fi

wait_for_health db
wait_for_health backend
wait_for_health frontend
compose ps
printf '%s\n' "启动完成。访问地址：http://<服务器IP>:<APP_PORT，默认 8080>"
printf '%s\n' "健康检查：http://<服务器IP>:<APP_PORT>/api/health ；查看日志：docker compose logs -f backend"
