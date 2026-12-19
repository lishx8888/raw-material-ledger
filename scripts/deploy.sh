#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd "$SCRIPT_DIR/.." && pwd)
COMPOSE_FILE="$PROJECT_DIR/compose.yaml"
ENV_FILE="$PROJECT_DIR/.env"

compose() {
    docker compose --project-directory "$PROJECT_DIR" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

wait_for_health() {
    service=$1
    attempts=60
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
    printf '%s\n' "错误：缺少根目录 .env，请先由 .env.example 创建并填写。" >&2
    exit 1
fi

compose config --quiet
compose up -d --build

wait_for_health db
wait_for_health backend
wait_for_health frontend
compose ps
printf '%s\n' "部署完成；请使用服务器地址和 APP_PORT 访问系统。"
