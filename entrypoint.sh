#!/usr/bin/env bash
set -euo pipefail

PUID="${PUID:-1026}"
PGID="${PGID:-100}"
APP_PORT="${APP_PORT:-8080}"
DATA_DIR="${DATA_DIR:-/app/data}"

mkdir -p "${DATA_DIR}"

if [ "${PUID}" = "0" ]; then
    exec uvicorn app.main:app --host 0.0.0.0 --port "${APP_PORT}"
fi

# 创建或复用指定 PGID / PUID，适配群晖 DSM 共享文件夹权限
if ! getent group "${PGID}" >/dev/null 2>&1; then
    groupadd -g "${PGID}" appgroup
fi

if ! getent passwd "${PUID}" >/dev/null 2>&1; then
    useradd -u "${PUID}" -g "${PGID}" -M -s /usr/sbin/nologin appuser
fi

chown -R "${PUID}:${PGID}" "${DATA_DIR}" || true

exec gosu "${PUID}:${PGID}" uvicorn app.main:app --host 0.0.0.0 --port "${APP_PORT}"
