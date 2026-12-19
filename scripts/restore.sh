#!/bin/sh
set -eu

umask 077
SCRIPT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd "$SCRIPT_DIR/.." && pwd)
COMPOSE_FILE="$PROJECT_DIR/compose.yaml"
ENV_FILE="$PROJECT_DIR/.env"
BACKUP_FILE=${BACKUP_FILE:-}
RESTORE_CONFIRM=${RESTORE_CONFIRM:-}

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
    printf '%s\n' "错误：未找到 Docker Compose 插件。" >&2
    exit 1
fi
if [ ! -f "$ENV_FILE" ]; then
    printf '%s\n' "错误：缺少根目录 .env。" >&2
    exit 1
fi
case "$BACKUP_FILE" in
    ""|*/*|*\\*|*..*|*[!A-Za-z0-9_.-]*)
        printf '%s\n' "错误：BACKUP_FILE 必须是备份卷 /backups 内的 .sql.gz 文件 basename。" >&2
        exit 1
        ;;
esac
case "$BACKUP_FILE" in
    *.sql.gz) ;;
    *)
        printf '%s\n' "错误：BACKUP_FILE 必须以 .sql.gz 结尾。" >&2
        exit 1
        ;;
esac
if [ -z "$RESTORE_CONFIRM" ]; then
    printf '%s\n' "错误：必须显式设置 RESTORE_CONFIRM=目标数据库名。" >&2
    exit 1
fi

compose config --quiet
if ! compose ps --status running --services | grep -F -x -q "db"; then
    printf '%s\n' "错误：db 服务未运行，恢复已取消。" >&2
    exit 1
fi
compose exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null'
target_db=$(compose exec -T db printenv POSTGRES_DB)
if [ "$RESTORE_CONFIRM" != "$target_db" ]; then
    printf '错误：RESTORE_CONFIRM 必须等于目标数据库名 %s。\n' "$target_db" >&2
    exit 1
fi

container_file="/backups/$BACKUP_FILE"
compose exec -T db sh -c '
    set -eu
    file=$1
    if [ ! -f "$file" ] || [ ! -s "$file" ]; then
        printf "%s\n" "备份文件不存在或为空。" >&2
        exit 1
    fi
    gzip -t "$file"
    if ! gzip -dc "$file" | sed -n "1,40p" | grep -q "PostgreSQL database dump"; then
        printf "%s\n" "备份不是可识别的 pg_dump plain SQL gzip 文件。" >&2
        exit 1
    fi
' sh "$container_file"

printf '警告：即将覆盖数据库 %s，目标备份为 db:%s。\n' "$target_db" "$container_file"
printf '%s\n' "将先停止 backend/frontend，并自动创建恢复前备份。"
compose stop backend frontend
BACKUP_LABEL=pre-restore "$SCRIPT_DIR/backup.sh"

if ! compose exec -T db sh -c '
    set -eu
    file=$1
    tmp="/backups/.restore_${POSTGRES_DB}_$$.sql"
    cleanup() {
        rm -f "$tmp"
    }
    trap cleanup 0
    trap "exit 1" 1 2 15

    gzip -dc "$file" > "$tmp"
    [ -s "$tmp" ]

    export PGPASSWORD="$POSTGRES_PASSWORD"
    dropdb --username="$POSTGRES_USER" --maintenance-db=postgres --no-password \
        --if-exists --force "$POSTGRES_DB"
    createdb --username="$POSTGRES_USER" --maintenance-db=postgres --no-password \
        --owner="$POSTGRES_USER" "$POSTGRES_DB"
    psql -X --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" --no-password \
        --set=ON_ERROR_STOP=1 --single-transaction --quiet --file="$tmp"
' sh "$container_file"; then
    printf '%s\n' "错误：恢复失败，不能视为成功；目标库可能为空或尚未恢复。" >&2
    printf '%s\n' "backend/frontend 未重新启动，恢复前备份仍保存在 /backups。" >&2
    exit 1
fi

if ! compose up -d --no-build backend frontend; then
    printf '%s\n' "错误：数据已导入，但应用服务启动失败，不能视为恢复成功。" >&2
    exit 1
fi
if ! wait_for_health backend || ! wait_for_health frontend; then
    printf '%s\n' "错误：数据已导入，但服务健康检查失败，请检查日志和恢复前备份。" >&2
    exit 1
fi

compose ps
printf '%s\n' "恢复完成，backend 和 frontend 均已通过健康检查。"
