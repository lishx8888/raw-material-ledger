#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd "$SCRIPT_DIR/.." && pwd)
COMPOSE_FILE="$PROJECT_DIR/compose.yaml"
ENV_FILE="$PROJECT_DIR/.env"
MODE=stop

usage() {
    cat <<'EOF'
用法：./scripts/stop.sh [选项]

停止原料台账系统服务。默认仅停止容器，保留容器与命名数据卷。
选项：
  --down       停止并移除容器与网络（仍保留命名数据卷，不删除数据库）
  -h, --help   显示本帮助
EOF
}

for arg in "$@"; do
    case "$arg" in
        --down) MODE=down ;;
        -h|--help) usage; exit 0 ;;
        *) printf '错误：不支持的参数 %s。\n' "$arg" >&2; usage >&2; exit 2 ;;
    esac
done

compose() {
    docker compose --project-directory "$PROJECT_DIR" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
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

compose config --quiet

if [ -z "$(compose ps -aq)" ]; then
    printf '%s\n' "当前项目没有已创建的容器，无需停止。"
    exit 0
fi

if [ "$MODE" = "down" ]; then
    printf '%s\n' "正在停止并移除容器与网络（保留命名数据卷）..."
    compose down --remove-orphans
else
    printf '%s\n' "正在停止服务（保留容器与命名数据卷）..."
    compose stop
fi

compose ps -a
printf '%s\n' "停止完成；数据库数据和备份命名卷均未删除。"
