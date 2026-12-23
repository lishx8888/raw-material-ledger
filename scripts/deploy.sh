#!/bin/sh
set -eu

# 兼容旧入口：实际逻辑统一由 start.sh 负责。
SCRIPT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
exec sh "$SCRIPT_DIR/start.sh" "$@"
