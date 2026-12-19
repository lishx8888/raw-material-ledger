#!/bin/sh
set -eu

umask 077
SCRIPT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd "$SCRIPT_DIR/.." && pwd)
COMPOSE_FILE="$PROJECT_DIR/compose.yaml"
ENV_FILE="$PROJECT_DIR/.env"

compose() {
    docker compose --project-directory "$PROJECT_DIR" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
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
    printf '%s\n' "错误：缺少根目录 .env，请先由 .env.example 创建并填写。" >&2
    exit 1
fi

compose config --quiet
if ! compose ps --status running --services | grep -F -x -q "db"; then
    printf '%s\n' "错误：db 服务未运行，未生成备份。" >&2
    exit 1
fi
compose exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null'

case "${BACKUP_LABEL:-}" in
    *[!A-Za-z0-9_-]*)
        printf '%s\n' "错误：BACKUP_LABEL 只能包含字母、数字、下划线和连字符。" >&2
        exit 1
        ;;
esac

backup_path=$(compose exec -T -e "BACKUP_LABEL=${BACKUP_LABEL:-}" db sh -c '
    set -eu
    umask 077

    retention=${BACKUP_RETENTION_DAYS:-30}
    case "$retention" in
        ""|*[!0-9]*)
            printf "%s\n" "BACKUP_RETENTION_DAYS 必须是非负整数。" >&2
            exit 1
            ;;
    esac

    timestamp=$(date -u +%Y%m%d_%H%M%S)
    label=${BACKUP_LABEL:-}
    if [ -n "$label" ]; then
        base="${POSTGRES_DB}_${label}_${timestamp}"
    else
        base="${POSTGRES_DB}_${timestamp}"
    fi

    final="/backups/${base}.sql.gz"
    if [ -e "$final" ]; then
        printf "%s\n" "目标备份文件已存在，拒绝覆盖。" >&2
        exit 1
    fi
    tmp_sql="/backups/.${base}.$$.sql"
    tmp_gz="${tmp_sql}.gz"
    cleanup() {
        rm -f "$tmp_sql" "$tmp_gz"
    }
    trap cleanup 0
    trap "exit 1" 1 2 15

    export PGPASSWORD="$POSTGRES_PASSWORD"
    pg_dump --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" --no-password \
        --format=plain --no-owner --no-acl --file="$tmp_sql"
    gzip -9 -c "$tmp_sql" > "$tmp_gz"
    gzip -t "$tmp_gz"
    [ -s "$tmp_gz" ]
    mv "$tmp_gz" "$final"
    rm -f "$tmp_sql"

    find /backups -maxdepth 1 -type f -name "${POSTGRES_DB}_*.sql.gz" \
        -mtime +"$retention" -delete
    printf "%s\n" "$final"
')

printf '备份完成：db:%s\n' "$backup_path"
printf '%s\n' "请将重要备份另行复制到运行容器和数据库卷之外的存储位置。"
